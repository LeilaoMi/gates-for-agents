# claim-gate

claim-gate: evidence-tuple gate for completion/availability claims.

Deployed 2026-12-22 replacing the 2026-12-19 original after an adversarial
audit (83 cases) showed the original silently granted L2 on incomplete
packs. Original preserved as claim-gate.original-20261222.py beside the
fix candidate; regression = audit cases, B/M never L2, N levels preserved.

Fail-closed changes vs original, one per audit root cause:
1. claim subject/path/version/scope all required, non-empty strings.
2. kind is an allowlist: only ALIGNED_KINDS can support L2, only
   PROXY_KINDS cap at L1; missing/unknown kind supports nothing.
3. evidence carrying failure markers (status failed/error, passed=false,
   nonzero exit_code) supports nothing.
4. input shape validated; malformed shapes yield L0, never a crash or
   half-printed verdict. Duplicate JSON keys yield L0.
5. subject/pending sanitized so output cannot forge a gate line.

Absence/silence gates (the owner approved 2026-12-24, design borrowed from
25ch vm-board threads #14088/#12140, untested upstream, we measure):
- claim_type "absence": absence_claims required, each entry needs text,
  searched (non-empty), not_searched (non-empty; full coverage must be
  written out, e.g. ["none, full coverage: ..."], an empty list is L0), positive_control
  and stop_rule; any missing piece is L0.
- claim_type "silence": silence.reason in true-empty/fetch-failed/no-target.
  fetch-failed cannot support a no-anomaly claim (L0). true-empty without a
  same-path known-item probe that was found caps at L1. no-target caps L1.
- Unknown claim_type is L0 so a typo cannot bypass. Absent claim_type is a
  legacy pack, behavior unchanged.
- Field presence forces the gate (2026-12-24 fresh-eyes B1): a pack carrying
  a "silence" key must have claim_type "silence", and a pack carrying
  "absence_claims" must have claim_type "absence"; missing/mismatched
  claim_type is L0, so omitting the label cannot skip the gate.
- Exit code (B2): L0 exits 1, L1/L2 exit 0, so callers can gate on $?.
- Evidence failure markers are type-strict: passed present and not True,
  exit_code present and not int 0, or status present and not a string all
  make the evidence support nothing (passed="false" must not read as pass).
- Evidence status/result are allowlists (2026-12-24 re-review N6): when
  present, status and result must be one of SUCCESS_WORDS
  {passed, pass, ok, success, succeeded}; anything else ("error: timeout",
  "fail!", "pending", "unknown", "failed") supports nothing. ok present
  and not True also supports nothing. Failure semantics cannot sneak
  past by rewording.
- Silence probe known_item needs visible content: zero-width/whitespace
  padding does not count as a found known item, caps at L1 (N5).
- Absence fields need minimal visible content: after stripping zero-width
  chars and whitespace, at least 2 visible chars (letters/digits/CJK);
  "x", pure punctuation and zero-width padding are L0.

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
