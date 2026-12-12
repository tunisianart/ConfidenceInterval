import os, re, json, hashlib, csv, datetime, sys

def out(status, msg):
    with open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a") as f:
        f.write(f"status={status}\n")
    open("result.txt", "w").write(msg)
    sys.exit(0)

def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

env = os.environ
user, owner = env["ISSUE_USER"], env["REPO_OWNER"]
if user.lower() != owner.lower():
    out("rejected", "Entries are only accepted from the ledger owner.")

labels = env.get("ISSUE_LABELS", "").split(",")

fields = {}
for m in re.finditer(r"^### (.+?)\s*\n+(.*?)(?=^### |\Z)", env["ISSUE_BODY"] or "", re.S | re.M):
    v = m.group(2).strip()
    fields[m.group(1).strip()] = "" if v in ("_No response_", "None") else v

etype = fields.get("Entry type", "")
backlog = False
if "correction" in labels:
    kind = "correction"
elif "entry" in labels and etype == "Resolution":
    kind = "resolution"
elif "entry" in labels and etype in ("New entry", "Backlog entry"):
    kind, backlog = "new-call", etype == "Backlog entry"
else:
    out("rejected", "Unrecognized entry type. Use the Log an entry or Correction form.")

records = []
if os.path.exists("ledger.jsonl"):
    records = [json.loads(l) for l in open("ledger.jsonl") if l.strip()]
calls = {r["id"]: r for r in records if r["kind"] == "new-call"}
resolved = {r["ref"] for r in records if r["kind"] == "resolution"}

def need(*names):
    miss = [n for n in names if not fields.get(n)]
    if miss:
        out("rejected", "Missing required fields: " + ", ".join(miss))

rec = {"seq": len(records) + 1, "issue": int(env["ISSUE_NUMBER"]), "repo": env["REPO"],
       "user": user, "ts": env["ISSUE_CREATED"], "kind": kind}

if kind == "new-call":
    need("Ticker", "Company", "Asset", "Indication", "Catalyst type", "Predicted outcome",
         "Probability", "Catalyst date", "Resolve by", "Success definition", "Resolution source")
    if backlog:
        need("Original call date")
        try:
            datetime.date.fromisoformat(fields["Original call date"])
        except ValueError:
            out("rejected", "Original call date must be formatted YYYY-MM-DD.")
    if "[x]" not in fields.get("Confirm", "").lower():
        out("rejected", "Confirmation box not ticked.")
    try:
        datetime.date.fromisoformat(fields["Resolve by"])
    except ValueError:
        out("rejected", "Resolve by must be a date formatted YYYY-MM-DD.")
    rec["id"] = f"{'B' if backlog else 'C'}-{len(calls) + 1:04d}"
    rec["data"] = {
        "ticker": fields["Ticker"].upper(), "company": fields["Company"], "asset": fields["Asset"],
        "indication": fields["Indication"], "catalyst": fields["Catalyst type"],
        "prediction": fields["Predicted outcome"], "probability": int(fields["Probability"].rstrip("%")),
        "catalyst_date": fields["Catalyst date"], "resolve_by": fields["Resolve by"],
        "criteria": fields["Success definition"], "source": fields["Resolution source"],
        "rationale": fields.get("Rationale", "")}
    if backlog:
        rec["data"].update({"backlog": True, "original_date": fields["Original call date"],
                            "proof": fields.get("Proof of original call", "")})
else:
    need("Call ID")
    cid = fields["Call ID"].upper()
    if cid not in calls:
        out("rejected", f"Call {cid} does not exist.")
    rec["ref"] = cid
    if kind == "resolution":
        need("Outcome", "Evidence link")
        if cid in resolved:
            out("rejected", f"Call {cid} already has a resolution. Submit a Correction instead.")
        rec["data"] = {"outcome": fields["Outcome"], "evidence": fields["Evidence link"], "notes": fields.get("Notes", "")}
    else:
        need("Field corrected", "Corrected text", "Reason")
        rec["data"] = {"field": fields["Field corrected"], "text": fields["Corrected text"], "reason": fields["Reason"]}

rec["prev"] = records[-1]["hash"] if records else "0" * 64
rec["hash"] = hashlib.sha256((rec["prev"] + "\n" + canon(rec)).encode()).hexdigest()
records.append(rec)
with open("ledger.jsonl", "a") as f:
    f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")

# Regenerate CSV
res, fix = {}, {}
for r in records:
    if r["kind"] == "resolution":
        res[r["ref"]] = r["data"]["outcome"]
    if r["kind"] == "correction" and r["data"]["field"] == "Outcome" and r["data"]["text"] in ("Correct", "Incorrect", "Void"):
        fix[r["ref"]] = r["data"]["text"]
with open("ledger.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["id", "ticker", "company", "asset", "catalyst", "prediction", "probability", "called_at", "resolve_by", "outcome", "brier", "type"])
    for r in records:
        if r["kind"] != "new-call":
            continue
        d, o = r["data"], fix.get(r["id"]) or res.get(r["id"], "")
        brier = round((d["probability"] / 100 - (o == "Correct")) ** 2, 4) if o in ("Correct", "Incorrect") else ""
        w.writerow([r["id"], d["ticker"], d["company"], d["asset"], d["catalyst"], d["prediction"],
                    d["probability"], r["ts"], d["resolve_by"], o or "Open", brier, "Backlog" if d.get("backlog") else "Live"])

label = rec.get("id") or rec["ref"]
out("accepted", f"Recorded as entry #{rec['seq']} ({label}). Hash `{rec['hash'][:12]}`. This issue is now locked.")
