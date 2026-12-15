import os, re, json, hashlib, csv, sys

def out(status, msg):
    with open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a") as f:
        f.write(f"status={status}\n")
    open("result.txt", "w").write(msg)
    sys.exit(0)

def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

env = os.environ
user = env["ISSUE_USER"]
if user.lower() != env["REPO_OWNER"].lower():
    out("rejected", "Entries are only accepted from the ledger owner.")

fields = {}
for m in re.finditer(r"^### (.+?)\s*\n+(.*?)(?=^### |\Z)", env["ISSUE_BODY"] or "", re.S | re.M):
    v = m.group(2).strip()
    fields[m.group(1).strip()] = "" if v in ("_No response_", "None") else v

etype = fields.get("Entry type", "")
if "Field corrected" in fields:
    kind = "correction"
elif etype == "Resolution":
    kind = "resolution"
elif etype == "New entry":
    kind = "new-call"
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
    need("Call timing", "Company or ticker", "Asset", "Indication", "Event type", "Position", "Resolution date")
    if "[x]" not in fields.get("Confirm", "").lower():
        out("rejected", "Confirmation box not ticked.")
    rec["id"] = f"C-{len(calls) + 1:04d}"
    rec["data"] = {"call_timing": fields["Call timing"], "company": fields["Company or ticker"], "asset": fields["Asset"],
                   "indication": fields["Indication"], "event": fields["Event type"],
                   "position": fields["Position"], "resolution_date": fields["Resolution date"],
                   "notes": fields.get("Notes", "")}
else:
    need("Call ID")
    cid = fields["Call ID"].upper()
    if cid not in calls:
        out("rejected", f"Call {cid} does not exist.")
    rec["ref"] = cid
    if kind == "resolution":
        need("Outcome")
        if fields["Outcome"] not in ("Correct", "Incorrect", "Void"):
            out("rejected", "Outcome must be Correct, Incorrect, or Void.")
        if cid in resolved:
            out("rejected", f"Call {cid} already has a resolution. Submit a Correction instead.")
        rec["data"] = {"outcome": fields["Outcome"]}
    else:
        need("Field corrected", "Corrected text", "Reason")
        rec["data"] = {"field": fields["Field corrected"], "text": fields["Corrected text"], "reason": fields["Reason"]}

rec["prev"] = records[-1]["hash"] if records else "0" * 64
rec["hash"] = hashlib.sha256((rec["prev"] + "\n" + canon(rec)).encode()).hexdigest()
records.append(rec)
with open("ledger.jsonl", "a") as f:
    f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")

res, fix = {}, {}
for r in records:
    if r["kind"] == "resolution":
        res[r["ref"]] = r["data"]["outcome"]
    if r["kind"] == "correction" and r["data"]["field"] == "Outcome" and r["data"]["text"] in ("Correct", "Incorrect", "Void"):
        fix[r["ref"]] = r["data"]["text"]
with open("ledger.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["id", "company_or_ticker", "asset", "indication", "event", "position", "call_timing", "called_at", "resolution_date", "outcome", "notes"])
    for r in records:
        if r["kind"] == "new-call":
            d = r["data"]
            w.writerow([r["id"], d["company"], d["asset"], d["indication"], d["event"], d["position"], d.get("call_timing", ""), r["ts"],
                        d["resolution_date"], fix.get(r["id"]) or res.get(r["id"], "Open"), d["notes"]])

label = rec.get("id") or rec["ref"]
out("accepted", f"Recorded as entry #{rec['seq']} ({label}). Hash `{rec['hash'][:12]}`. This issue is now locked.")
