#!/usr/bin/env python3
"""claim-gate: evidence-tuple gate for completion/availability claims.

Fail-closed rewrite after an adversarial audit showed an earlier version
silently granted L2 on incomplete packs; the audit cases are kept as
regression tests (see test_gate.py).

Fail-closed changes vs original, one per audit root cause:
1. claim subject/path/version/scope all required, non-empty strings.
2. kind is an allowlist: only ALIGNED_KINDS can support L2, only
   PROXY_KINDS cap at L1; missing/unknown kind supports nothing.
3. evidence carrying failure markers (status failed/error, passed=false,
   nonzero exit_code) supports nothing.
4. input shape validated; malformed shapes yield L0, never a crash or
   half-printed verdict. Duplicate JSON keys yield L0.
5. subject/pending sanitized so output cannot forge a gate line.

Absence/silence gates:
- claim_type "absence": absence_claims required, each entry needs text,
  searched, not_searched (each at least 2 visible chars, see below;
  full coverage must be
  written out, e.g. ["none"], an empty list is L0), positive_control
  and stop_rule; any missing piece is L0.
- claim_type "silence": silence.reason in true-empty/fetch-failed/no-target.
  fetch-failed cannot support a no-anomaly claim (L0). true-empty without a
  same-path known-item probe that was found caps at L1. no-target caps L1.
- Unknown claim_type is L0 so a typo cannot bypass. Absent claim_type is a
  legacy pack, behavior unchanged.
- Field presence forces the gate: a pack carrying
  a "silence" key must have claim_type "silence", and a pack carrying
  "absence_claims" must have claim_type "absence"; missing/mismatched
  claim_type is L0, so omitting the label cannot skip the gate.
- Exit code: L0 exits 1, L1/L2 exit 0, so callers can gate on $?.
- Evidence failure markers are type-strict: passed present and not True,
  exit_code present and not int 0, or status present and not a string all
  make the evidence support nothing (passed="false" must not read as pass).
- Evidence status/result are allowlists: when
  present, status and result must be one of SUCCESS_WORDS
  {passed, pass, ok, success, succeeded}; anything else ("error: timeout",
  "fail!", "pending", "unknown", "failed") supports nothing. ok present
  and not True also supports nothing. Failure semantics cannot sneak
  past by rewording.
- Silence probe known_item needs visible content: zero-width/whitespace
  padding does not count as a found known item, caps at L1.
- Absence fields need minimal visible content: after stripping zero-width
  chars and whitespace, at least 2 visible chars (letters/digits/CJK);
  "x", pure punctuation and zero-width padding are L0.
"""
import hashlib, json, re, sys

PROXY_KINDS = {"runner-selfcheck", "sandbox-test", "list-api", "ci", "snapshot"}
ALIGNED_KINDS = {"user-e2e", "user-path", "production", "live"}
FIELDS = ("subject", "path", "version", "scope")
SUCCESS_WORDS = {"passed", "pass", "ok", "success", "succeeded"}

def clean(s):
    if s is None:
        return "?"
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(s)).strip() or "?"

def valid_str(v):
    return isinstance(v, str) and bool(v.strip()) and not re.search(r"[\x00-\x1f\x7f]", v)

def evidence_failed(ev):
    for key in ("status", "result"):
        if key in ev:
            v = ev[key]
            if not isinstance(v, str) or v.strip().lower() not in SUCCESS_WORDS:
                return True
    if "passed" in ev and ev["passed"] is not True:
        return True
    if "ok" in ev and ev["ok"] is not True:
        return True
    if "exit_code" in ev:
        ec = ev["exit_code"]
        if isinstance(ec, bool) or not isinstance(ec, int) or ec != 0:
            return True
    return False

def visible_str(v):
    """String with at least one visible (non zero-width/space) char."""
    return valid_str(v) and bool(re.sub(r"[​‌‍﻿\s]", "", v))

def meaningful(v):
    """Absence-field content: >=2 visible chars after zero-width strip.

    Short but real scopes ("all", "none") are legitimate; only
    single-char / punctuation-only / zero-width padding is L0.
    """
    if not valid_str(v):
        return False
    stripped = re.sub(
        r"[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e"
        r"\u2060-\u2064\u206a-\u206f\ufeff\s]", "", v)
    visible = re.findall(r"[0-9A-Za-z一-鿿]", stripped)
    return len(visible) >= 2

def judge(pack):
    if not isinstance(pack, dict):
        return "L0", "pack is not an object"
    # channel_health 类型严格：出现就须是字符串，数组等混淆形态判 L0，
    # 不许 ["known-broken"] 这类写法绕过 known-broken 拦截。
    claim0 = pack.get("claim")
    for holder in (pack, claim0 if isinstance(claim0, dict) else {}):
        if "channel_health" in holder:
            ch = holder["channel_health"]
            if not isinstance(ch, str):
                return "L0", "channel_health malformed (not a string)"
            if ch.strip().lower().replace("_", "-") == "known-broken":
                return "L0", "channel known-broken: success prediction blocked"
    claim = pack.get("claim")
    if not isinstance(claim, dict) or not all(valid_str(claim.get(f)) for f in FIELDS):
        return "L0", "claim fields missing/empty/non-string"
    evidence = pack.get("evidence", [])
    pending = pack.get("pending", [])
    # pending 畸形（非数组/条目非字符串）一律 L0，不封顶 L1 放行
    if not isinstance(pending, list) or not all(
            valid_str(p) for p in pending):
        return "L0", "pending malformed (not a list of strings)"
    if not isinstance(evidence, list):
        return "L0", "evidence is not a list"
    aligned = proxy = False
    for ev in evidence:
        if not isinstance(ev, dict) or evidence_failed(ev):
            continue
        kind = ev.get("kind")
        if kind not in ALIGNED_KINDS and kind not in PROXY_KINDS:
            continue
        if all(ev.get(f) == claim[f] for f in FIELDS):
            if kind in ALIGNED_KINDS:
                aligned = True
            else:
                proxy = True
        elif ev.get("subject") == claim["subject"]:
            proxy = True
    # Criteria-source gate:
    # screening/evaluation criteria must trace to owner's own words.
    # criteria: [{text, source: "owner-quote"|"self-added", quote, quote_ref}]
    # self-added criteria cap at L1 and must be flagged in the report;
    # malformed criteria fail closed to L0.
    # report_type "screening"/"evaluation" REQUIRES criteria (omitting the
    # field must not bypass the gate); unknown report_type fails closed so
    # a typo cannot bypass either. report_type is required: absent is L0.
    # quote authenticity is NOT machine-verifiable here: quote_ref (message
    # id / date / file) is required so a human can audit it; a fabricated
    # quote with a fabricated ref still passes this gate.
    report_type = pack.get("report_type")
    if report_type is None:
        return "L0", "report_type required (omitting it must not bypass criteria gate)"
    if report_type not in ("screening", "evaluation", "other"):
        return "L0", "unknown report_type"
    criteria = pack.get("criteria")
    if report_type in ("screening", "evaluation") and criteria is None:
        return "L0", "screening/evaluation pack without criteria"
    self_added = []
    if criteria is not None:
        if not isinstance(criteria, list) or not criteria:
            return "L0", "criteria present but empty/not a list"
        for c in criteria:
            if not isinstance(c, dict) or not valid_str(c.get("text")):
                return "L0", "criteria entry malformed"
            src = c.get("source")
            if src == "owner-quote":
                if not valid_str(c.get("quote")):
                    return "L0", "owner-quote criterion without quote"
                if not valid_str(c.get("quote_ref")):
                    return "L0", "owner-quote criterion without quote_ref"
            elif src == "self-added":
                self_added.append(clean(c["text"]))
            else:
                return "L0", "criterion source missing/unknown"
    # Absence/silence gates (see module docstring). cap_reason caps at L1.
    cap_reason = None
    claim_type = pack.get("claim_type")
    if claim_type is not None and claim_type not in ("absence", "silence"):
        return "L0", "unknown claim_type"
    if "silence" in pack and claim_type != "silence":
        return "L0", "silence field present but claim_type is not silence"
    if "absence_claims" in pack and claim_type != "absence":
        return "L0", "absence_claims present but claim_type is not absence"
    if claim_type == "absence":
        ac = pack.get("absence_claims")
        if not isinstance(ac, list) or not ac:
            return "L0", "absence pack without absence_claims"
        for entry in ac:
            if not isinstance(entry, dict) or not meaningful(entry.get("text")):
                return "L0", "absence_claims entry malformed"
            searched = entry.get("searched")
            searched_ok = meaningful(searched) or (
                isinstance(searched, list) and searched
                and all(meaningful(s) for s in searched))
            if not searched_ok:
                return "L0", "absence claim without searched scope"
            if "not_searched" not in entry:
                return "L0", "absence claim without not_searched"
            ns = entry["not_searched"]
            ns_ok = meaningful(ns) or (
                isinstance(ns, list) and ns
                and all(meaningful(s) for s in ns))
            if not ns_ok:
                return "L0", "absence claim not_searched malformed"
            if not meaningful(entry.get("positive_control")):
                return "L0", "absence claim without positive_control"
            if not meaningful(entry.get("stop_rule")):
                return "L0", "absence claim without stop_rule"
    if claim_type == "silence":
        silence = pack.get("silence")
        if not isinstance(silence, dict):
            return "L0", "silence pack without silence object"
        reason = silence.get("reason")
        if reason not in ("true-empty", "fetch-failed", "no-target"):
            return "L0", "silence reason missing/unknown"
        if reason == "fetch-failed":
            return "L0", "fetch-failed silence cannot support a no-anomaly claim"
        if reason == "no-target":
            cap_reason = "silence is no-target, nothing was actually observed"
        if reason == "true-empty":
            probe = silence.get("probe")
            known_item = probe.get("known_item") if isinstance(
                probe, dict) else None
            probe_ok = (isinstance(probe, dict)
                        and isinstance(known_item, str)
                        and len(re.findall(r"[0-9A-Za-z一-鿿]",
                                           known_item)) >= 4
                        and probe.get("result") == "found")
            if not probe_ok:
                cap_reason = "true-empty without a found known-item probe"
    if aligned and not pending and not self_added and not cap_reason:
        return "L2", "aligned evidence on claim path, nothing pending"
    if cap_reason and (aligned or proxy):
        return "L1", cap_reason
    if self_added and (aligned or proxy):
        return "L1", "self-added criteria unconfirmed by owner: " + "; ".join(self_added)
    if aligned or proxy:
        return "L1", "only proxy-path/misaligned evidence or pending remains"
    return "L0", "no aligned evidence"

def no_dupes(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"duplicate key: {k}")
        obj[k] = v
    return obj

USAGE = """usage: claim-gate.py [pack.json]
  无参数从 stdin 读 pack JSON；--help 显示本用法。
  输出 claim-gate: L0/L1/L2 一行；退出码 L0=1，L1/L2=0，用法错误=2。
  pack 格式见本文件 docstring（claim/evidence/pending，及
  claim_type=absence|silence、report_type=screening|evaluation 扩展）。"""

def main():
    args = sys.argv[1:]
    if args in (["--help"], ["-h"]):
        print(USAGE)
        return 0
    if len(args) > 1 or (args and args[0].startswith("-")):
        print(USAGE, file=sys.stderr)
        return 2
    if args:
        try:
            with open(args[0], encoding="utf-8") as f:
                raw = f.read()
        except (OSError, UnicodeDecodeError) as e:
            print(f"claim-gate: 读不了 {args[0]}（{e}）", file=sys.stderr)
            return 2
    else:
        try:
            raw = sys.stdin.buffer.read().decode("utf-8")
        except UnicodeDecodeError as e:
            print(f"claim-gate: stdin 不是合法 UTF-8（{e}）", file=sys.stderr)
            return 2
    gid = hashlib.sha256(raw.encode()).hexdigest()[:8]
    try:
        pack = json.loads(raw, object_pairs_hook=no_dupes)
        level, why = judge(pack)
    except Exception as e:
        pack, level, why = {}, "L0", f"unparseable input: {type(e).__name__}"
    claim = pack.get("claim") if isinstance(pack, dict) else None
    subject = clean(claim.get("subject")) if isinstance(claim, dict) else "?"
    pending = pack.get("pending", []) if isinstance(pack, dict) else []
    pending_list = [clean(p) for p in pending] if isinstance(pending, list) else ["invalid-pending"]
    if level == "L0":
        print(f"未驗證的推測：{subject}（無對齊證據）")
    elif level == "L1":
        print(f"{subject}：代理路徑已驗，用戶路徑未確認" + (f"（待：{','.join(pending_list)}）" if pending_list else ""))
    else:
        print(f"{subject}：用戶路徑已驗")
    print(f"claim-gate: {level} id={gid} pending={','.join(pending_list) or '-'} ({why})")
    return 1 if level == "L0" else 0

if __name__ == "__main__":
    sys.exit(main())
