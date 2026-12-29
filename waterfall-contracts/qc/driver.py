"""Quality-run driver. `python qc/driver.py <case.json> <run_dir> <stage> [<stage> ...]`

Each call ingests any answers found in <run_dir>/answers/<field_id>.json, runs every column that is
ready (code columns, insufficient columns), and writes a prompt file for each column that now needs
a writer. Prints what is pending. Nothing is sent anywhere: a writer reads prompts/ and writes answers/."""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from harness.runner import run_column, _insufficient_object
from harness.prompt import build
from harness import rhythm, schema as sch

PASS_THROUGH = ("first_party_evidence", "research_brief_path", "research_brief_sha256", "site_url")


class Pending(Exception):
    pass


def main(case_path, run_dir, stages):
    case = json.load(open(case_path))
    ctx = {k: v for k, v in case.items() if not k.startswith("_")}
    for d in ("prompts", "answers", "results"):
        os.makedirs(os.path.join(run_dir, d), exist_ok=True)
    cols = []
    for st in stages:
        cols += json.load(open(os.path.join(ROOT, "contracts", f"{st}.json")))["columns"]
    ids = {c["field_id"] for c in cols}
    done = {}
    for f in os.listdir(os.path.join(run_dir, "results")):
        r = json.load(open(os.path.join(run_dir, "results", f)))
        done[r["field_id"]] = r
        ctx[r["field_id"]] = r["output"]
    pending, progressed = [], True
    while progressed:
        progressed, pending = False, []
        for c in cols:
            fid = c["field_id"]
            if fid in done:
                continue
            roots = {r["ref"].split(".")[0] for r in c["reads"]}
            if any(x in ids and x not in done for x in roots):
                continue                      # an upstream column of this run has not finished
            ans = os.path.join(run_dir, "answers", fid + ".json")

            def model(system, user, _fid=fid, _ans=ans):
                if os.path.exists(_ans):
                    return open(_ans, encoding="utf-8").read()
                with open(os.path.join(run_dir, "prompts", _fid + ".txt"), "w", encoding="utf-8") as fh:
                    fh.write("=== SYSTEM ===\n" + system + "\n\n=== USER ===\n" + user + "\n")
                raise Pending()

            if c.get("execution") == "code" and fid == "L4-909":
                parts = {}
                for r in c["reads"]:
                    root = r["ref"].split(".")[0]
                    up = ctx.get(root) or {}
                    parts[root] = up.get("value") if up.get("status") == "OK" else None
                m = rhythm.measure(parts)
                out = _insufficient_object(c["output_schema"], [])
                props = c["output_schema"]["properties"]
                for k, v in m.items():
                    if k in props:
                        out[k] = v
                if "summary" in props:
                    out["summary"] = "Computed by code from %d part(s); skipped: %s" % (len(m["items"]), ", ".join(m["parts_skipped"]) or "none")
                res = {"field_id": fid, "called_model": False, "output": out, "schema_errors": sch.validate(out, c["output_schema"]),
                       "leaks": [], "untraceable_numbers": [], "passed": True, "by_code": True}
                res["passed"] = not res["schema_errors"]
            else:
                try:
                    res = run_column(c, ctx, model)
                except Pending:
                    pending.append(fid)
                    continue
            if fid == "L1-000" and res["output"].get("status") == "OK":   # pass-through fields are copied by code
                for k in PASS_THROUGH:
                    if k in c["output_schema"]["properties"] and k in ctx["user_input"]:
                        res["output"][k] = ctx["user_input"][k]
                res["schema_errors"] = sch.validate(res["output"], c["output_schema"])
                res["passed"] = not res["schema_errors"] and not res["leaks"] and not res["untraceable_numbers"]
            built = build(c, ctx)
            res["prompt_user"] = built["user"]
            json.dump(res, open(os.path.join(run_dir, "results", fid + ".json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
            done[fid] = res
            ctx[fid] = res["output"]
            progressed = True
    todo = [c["field_id"] for c in cols if c["field_id"] not in done]
    print(json.dumps({"done": len(done), "pending_prompts": pending, "waiting_on_upstream": [t for t in todo if t not in pending]}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
