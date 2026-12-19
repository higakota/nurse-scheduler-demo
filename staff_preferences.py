"""優先配置の評価と、午前・午後の勤務を変えない昼の会の表示。氏名は条件に使わない。"""
import time
from datetime import date

CLINICAL = "ABCDW"
LOCAL_WORK = "ABCDWMO"

def senior_missing(problem, d, rows):
    if not problem.get("senior_enabled", any(p.get("senior") for p in problem["people"])):
        return 0
    return sum(bool(req[0]) and not any(p.get("senior") and p["role"] == "nurse" and row[h] in CLINICAL
               for p, row in zip(problem["people"], rows)) for h, req in enumerate(problem["requirements"][d]))

def total_senior_missing(problem, grid):
    return sum(senior_missing(problem, d, rows) for d, rows in enumerate(grid))

def roster_notices(days, people, grid, monthly, doctors=None, senior_enabled=None):
    from meeting_rules import is_noon
    notices = []
    enabled = any(p.get("senior") and p["role"] == "nurse" for p in people) if senior_enabled is None else senior_enabled
    for d, day in enumerate(days):
        rows = grid[d]
        closed = date.fromisoformat(day).weekday() == 6 or day in monthly.get("closures", {})
        for h, label in enumerate(("午前", "午後")):
            clinical = bool((doctors or {}).get(day, {}).get(("am", "pm")[h])) if doctors is not None else any(row[h] in CLINICAL for row in rows)
            if h == 1 and date.fromisoformat(day).weekday() == 4:
                clinical = False
            if enabled and not closed and clinical and not any(p.get("senior") and p["role"] == "nurse" and row[h] in CLINICAL for p,row in zip(people,rows)):
                notices.append(day + " " + label + "：大ベテランを配置できていません（優先配置の確認）。")
        for meeting in monthly.get("meetings", []):
            if is_noon(meeting) and meeting["date"] == day:
                for p,row in zip(people,rows):
                    if str(p["id"]) in meeting["participants"] and not any(c in LOCAL_WORK for c in row):
                        notices.append(day + " " + p["name"] + "：" + meeting["title"] + "（昼）は、全日休み・終日不在のため出席しません。")
    return list(dict.fromkeys(notices))

def improve_senior(problem, grid, partial=False, maximum=5, seconds=.2):
    """自院の2人・2日の交換だけを検討。必須条件、希望した半休、6連勤・自動半休を保護する。"""
    if not any(p.get("senior") for p in problem["people"]):
        return grid
    from scheduler_engine import allocate, verify, six_day_runs, automatic_half_rest, draft_shortages
    deadline = time.monotonic() + max(0, seconds)
    result = list(grid)
    people = problem["people"]
    seniors = [i for i,p in enumerate(people) if p.get("senior") and p["role"] == "nurse" and not p["is_help"]]
    others = [i for i,p in enumerate(people) if not p.get("senior") and p["role"] == "nurse" and not p["is_help"]]
    abstract = lambda row: "".join("W" if c in "ABCD" else c for c in row)
    score = lambda rows: sum(automatic_half_rest(problem,d,i,row) for d,day in enumerate(rows) for i,row in enumerate(day))
    baseline_runs = len(six_day_runs(problem, result))
    while time.monotonic() < deadline:
        changed = False
        for d in range(len(result)):
            if not senior_missing(problem,d,result[d]):
                continue
            for e in range(len(result)):
                if e == d:
                    continue
                for i in seniors:
                    for j in others:
                        if time.monotonic() >= deadline:
                            return result
                        candidate = list(result)
                        valid = True
                        for day in (d,e):
                            pairs = [abstract(row) for row in result[day]]
                            pairs[i],pairs[j] = pairs[j],pairs[i]
                            if any(pairs[k] not in problem["options"][day][k] or
                                   ((day,k) in problem.get("requested_half_rests",set()) and pairs[k] != abstract(result[day][k])) for k in (i,j)):
                                valid = False; break
                            candidate[day] = allocate(problem,day,pairs,partial=partial)
                            if candidate[day] is None:
                                valid = False; break
                        if not valid or sum(senior_missing(problem,k,candidate[k]) for k in (d,e)) >= sum(senior_missing(problem,k,result[k]) for k in (d,e)):
                            continue
                        if score(candidate) > score(result) or len(six_day_runs(problem,candidate)) > baseline_runs:
                            continue
                        if partial and any({r["area"]:r["missing"] for r in draft_shortages(problem,k,candidate[k])} !=
                                           {r["area"]:r["missing"] for r in draft_shortages(problem,k,result[k])} for k in (d,e)):
                            continue
                        if verify(problem,candidate,allow_shortages=partial,max_full_days=maximum):
                            continue
                        result = candidate; changed = True; break
                    if changed: break
                if changed: break
            if changed: break
        if not changed: break
    return result
