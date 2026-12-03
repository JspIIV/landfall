"""Landfall's rules, exercised through the real contract against a stub of the GenLayer runtime.

    python tests/landfall_rules.py           unit checks: LI.FI records and receipts served from memory
    python tests/landfall_rules.py --live    the same contract code against the real LI.FI API and the real RPCs,
                                             on real mainnet transfers (no chain is written)
"""

import io
import json
import os
import sys
import types
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONTRACT = os.path.join(HERE, "..", "contracts", "landfall.py")
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"


class _Store:
    def __init__(self, kind): self.kind = kind
    def __class_getitem__(cls, item): return cls("map" if isinstance(item, tuple) else "list")
    def make(self): return {} if self.kind == "map" else []


class _Address:
    def __init__(self, h): self.as_hex = str(h)


class _Return:
    def __init__(self, calldata): self.calldata = calldata


class RoundFailed(Exception):
    pass


class _Res:
    def __init__(self, status, body): self.status, self.body = status, body


class _Web:
    """Serves LI.FI records and receipts from memory, or the real internet when live."""

    def __init__(self, live=False):
        self.live = live
        self.lifi = {}       # tx -> (status, doc)
        self.receipts = {}   # (rpc url, tx) -> receipt dict or None (unreachable) or "missing"
        self.calls = []

    def get(self, url):
        self.calls.append(("GET", url))
        if self.live:
            req = urllib.request.Request(url, headers={"user-agent": "landfall-tests/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return _Res(r.status, r.read())
            except urllib.error.HTTPError as e:
                return _Res(e.code, e.read())
        tx = url.split("txHash=")[-1]
        status, doc = self.lifi.get(tx, (404, {"message": "not found"}))
        if isinstance(doc, dict) and isinstance(doc.get("sending"), dict) and not doc.get("_foreign"):
            doc = dict(doc, sending=dict(doc["sending"], txHash=tx))
        return _Res(status, json.dumps(doc).encode())

    def post(self, url, body=b"", headers=None):
        self.calls.append(("POST", url))
        if self.live:
            req = urllib.request.Request(url, data=body, headers={"content-type": "application/json", "user-agent": "landfall-tests/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return _Res(r.status, r.read())
            except urllib.error.HTTPError as e:
                return _Res(e.code, e.read())
        tx = json.loads(body)["params"][0]
        got = self.receipts.get((url, tx), "missing")
        if got is None:
            raise IOError("unreachable")
        return _Res(200, json.dumps({"jsonrpc": "2.0", "id": 1, "result": None if got == "missing" else got}).encode())


class _VM:
    Return = _Return

    def run_nondet(self, lead, agree):
        leader = lead()
        if not agree(_Return(leader)):
            raise RoundFailed("validators did not agree")
        return leader


def load(live=False):
    gl = types.ModuleType("genlayer")
    gl.public = types.SimpleNamespace(write=lambda fn: fn, view=lambda fn: fn)
    gl.message = types.SimpleNamespace(sender_address=_Address("0x" + "1" * 40))
    gl.nondet = types.SimpleNamespace(web=_Web(live))
    gl.vm = _VM()
    gl.storage = types.SimpleNamespace(TreeMap=_Store, DynArray=_Store)
    gl.contract = types.SimpleNamespace(Contract=object)
    gl.Address = _Address
    sys.modules["genlayer"] = gl
    module = types.ModuleType("landfall_under_test")
    exec(compile(io.open(CONTRACT, encoding="utf-8").read(), CONTRACT, "exec"), module.__dict__)
    return module, gl


def fresh(module):
    c = module.Landfall.__new__(module.Landfall)
    for field, declared in module.Landfall.__annotations__.items():
        if isinstance(declared, _Store):
            setattr(c, field, declared.make())
    c.__init__()
    return c


RESULTS = []


def check_(label, cond):
    RESULTS.append((label, bool(cond)))
    print(("  ok  " if cond else " FAIL "), label)


def H(n): return "0x" + format(n, "064x")


USDC_ARB = "0xaf88d065e77c8cc2239327c5edb3a432268e5831"
USDT_BSC = "0x55d398326f99059ff775485246999027b3197955"
ALICE = "0x" + "a1" * 20
BOB = "0x" + "b0" * 20


def record(status="DONE", sub="COMPLETED", to_chain=42161, token=USDC_ARB, to=BOB, frm=ALICE, minimum=5059658,
           recv_tx=None, recv_chain=None, recv_token=None, src_chain=8453):
    doc = {"status": status, "substatus": sub, "tool": "layerswap", "fromAddress": frm, "toAddress": to,
           "sending": {"chainId": src_chain, "txHash": H(1), "token": {"address": "0x" + "11" * 20}},
           "receiving": {"chainId": recv_chain if recv_chain is not None else to_chain, "txHash": recv_tx or H(2),
                         "token": {"address": recv_token or token}, "amount": "5108719"},
           "quote": {"action": {"toChainId": to_chain, "toToken": {"address": token, "symbol": "USDC", "decimals": 6}, "toAddress": to},
                     "estimate": {"toAmountMin": str(minimum)}}}
    if minimum is None:
        del doc["quote"]["estimate"]["toAmountMin"]
    return doc


def receipt(transfers, ok=True):
    return {"status": "0x1" if ok else "0x0", "logs": [
        {"address": t, "topics": [TRANSFER, "0x" + "0" * 24 + f[2:], "0x" + "0" * 24 + r[2:]], "data": hex(a)} for t, f, r, a in transfers]}


def unit():
    module, gl = load()
    web = gl.nondet.web
    J = json.loads
    A, B = module.CHAINS[42161][1], module.CHAINS[42161][2]
    BA, BB = module.CHAINS[56][1], module.CHAINS[56][2]

    def serve(tx, doc, rcpt, chain_urls=(A, B), recv=None, status=200):
        web.lifi[tx] = (status, doc)
        for u in chain_urls:
            web.receipts[(u, recv or H(2))] = rcpt

    def fails(fn):
        try:
            fn()
            return False
        except RoundFailed:
            return True

    c = fresh(module)
    print("what the court will rule on")
    check_("a hash that is not 32 bytes of hex is refused", not J(c.rule("0x1234"))["ok"] and not J(c.rule("hello"))["ok"])
    check_("nothing was fetched for a malformed hash", not web.calls)

    print("\nverdicts")
    serve(H(10), record(), receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 5108719)]))
    r = J(c.rule(H(10)))
    rec = J(c.verdict(H(10)))
    check_("DELIVERED when the recipient got at least LI.FI's quoted minimum of the quoted token", r["verdict"] == "DELIVERED" and rec["received"] == "5108719" and rec["promised_min"] == "5059658")
    check_("the record names both sources and the evidence digest", rec["sources"]["promise"].endswith(H(10)) and rec["sources"]["delivery"] == [A, B] and len(rec["evidence"]) == 64)
    check_("delivered() is true only for DELIVERED", c.delivered(H(10)) is True and c.delivered(H(999)) is False)
    check_("a final ruling is never changed", "already ruled" in J(c.rule(H(10)))["error"])
    check_("upper-case hashes are the same transfer", J(c.verdict(H(10).upper().replace("0X", "0x")))["verdict"] == "DELIVERED")

    serve(H(11), record(), receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 4000000)]), recv=H(2))
    check_("SHORT when the quoted token arrived below the quoted minimum", J(c.rule(H(11)))["verdict"] == "SHORT")
    serve(H(12), record(), receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 3000000), (USDC_ARB, "0x" + "dd" * 20, BOB, 3000000)]), recv=H(2))
    check_("transfers to the recipient in one receipt are summed", J(c.rule(H(12)))["verdict"] == "DELIVERED")
    serve(H(13), record(), receipt([("0x" + "99" * 20, "0x" + "cc" * 20, BOB, 9000000)]), recv=H(2))
    check_("WRONG_TOKEN when the recipient got something else", J(c.rule(H(13)))["verdict"] == "WRONG_TOKEN")
    serve(H(14), record(), receipt([(USDC_ARB, "0x" + "cc" * 20, ALICE, 9000000)]), recv=H(2))
    check_("NOT_DELIVERED when the quoted token went to someone else", J(c.rule(H(14)))["verdict"] == "NOT_DELIVERED")
    serve(H(15), record(), receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 9000000)], ok=False), recv=H(2))
    check_("NOT_DELIVERED when the receiving transaction reverted", "reverted" in J(c.rule(H(15)))["why"])
    serve(H(16), record(recv_tx=H(77)), "missing", recv=H(77))
    r = J(c.rule(H(16)))
    check_("a receiving transaction the chain does not show is not ruled (a pruned node is not evidence)", r["verdict"] == "PENDING" and J(c.verdict(H(16)))["exists"] is False)
    serve(H(17), record(status="FAILED", sub="UNKNOWN_ERROR"), receipt([]), recv=H(2))
    posts = sum(1 for m, _ in web.calls if m == "POST")
    check_("NOT_DELIVERED when LI.FI records a failure, with no chain read", J(c.rule(H(17)))["verdict"] == "NOT_DELIVERED" and sum(1 for m, _ in web.calls if m == "POST") == posts)
    serve(H(18), record(sub="REFUNDED", recv_chain=56, recv_token=USDT_BSC, recv_tx=H(3), src_chain=56), receipt([(USDT_BSC, "0x" + "cc" * 20, ALICE, 5209866)]), chain_urls=(BA, BB), recv=H(3))
    r = J(c.rule(H(18)))
    check_("REFUNDED when LI.FI refunded and the refund receipt pays the sender back on the source chain", r["verdict"] == "REFUNDED" and J(c.verdict(H(18)))["to"] == ALICE)
    serve(H(19), record(sub="REFUNDED", recv_chain=56, recv_token=USDT_BSC, recv_tx=H(4), src_chain=56), receipt([(USDT_BSC, "0x" + "cc" * 20, BOB, 5209866)]), chain_urls=(BA, BB), recv=H(4))
    check_("a refund the sender never received is NOT_DELIVERED", J(c.rule(H(19)))["verdict"] == "NOT_DELIVERED")
    serve(H(20), record(recv_chain=10), receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 9000000)]), recv=H(2))
    check_("a receiving transaction on another chain than quoted is NOT_DELIVERED", "not the quoted chain" in J(c.rule(H(20)))["why"])

    print("\nno ruling, and nothing stored")
    for label, tx, doc, rc, want in [
        ("a transfer LI.FI does not know", H(30), None, None, "PENDING"),
        ("a transfer still in flight", H(31), record(status="PENDING", sub="WAIT_DESTINATION_TRANSACTION"), None, "PENDING"),
        ("a chain the court does not read", H(32), record(to_chain=1151111081099710), None, "UNCHECKABLE"),
        ("a native-coin delivery", H(33), record(token="0x0000000000000000000000000000000000000000"), None, "UNCHECKABLE"),
        ("a record with no toAmountMin", H(34), record(minimum=None), receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 1)]), "UNCHECKABLE"),
    ]:
        if doc is not None:
            serve(tx, doc, rc, recv=H(2))
        r = J(c.rule(tx))
        check_(label + ": " + want, r["ok"] is False and r["verdict"] == want and J(c.verdict(tx))["exists"] is False)
    web.lifi[H(35)] = (200, record())
    web.receipts[(A, H(2))] = receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 5108719)])
    web.receipts[(B, H(2))] = receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 4000000)])
    check_("two RPCs that disagree: SPLIT", J(c.rule(H(35)))["verdict"] == "SPLIT" and J(c.verdict(H(35)))["exists"] is False)
    web.receipts[(B, H(2))] = None
    check_("an RPC that cannot be reached: nothing changes", J(c.rule(H(35)))["verdict"] == "UNREADABLE")
    web.lifi[H(36)] = (500, {"oops": True})
    check_("LI.FI answering with an error: nothing changes", J(c.rule(H(36)))["verdict"] == "UNREADABLE")
    web.receipts[(B, H(2))] = receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 5108719)])
    check_("once both RPCs agree, the same transfer is ruled", J(c.rule(H(35)))["verdict"] == "DELIVERED")

    print("\nhostile and malformed records")
    foreign = dict(record(), _foreign=True)
    serve(H(42), foreign, receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 9000000)]), recv=H(2))
    r = J(c.rule(H(42)))
    check_("a LI.FI record that a different transaction started is not about this hash: no ruling", r["verdict"] == "PENDING" and J(c.verdict(H(42)))["exists"] is False)
    bad = record()
    bad["quote"]["action"]["toAddress"] = "not an address"
    bad["toAddress"] = "<script>"
    serve(H(40), bad, receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 9000000)]), recv=H(2))
    check_("a record whose recipient is not an address is not ruled", J(c.rule(H(40)))["verdict"] == "UNCHECKABLE")
    weird = receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 9000000)])
    weird["logs"].append({"address": USDC_ARB, "topics": [TRANSFER], "data": "0x" + "ff" * 32})
    weird["logs"].append({"address": USDC_ARB, "topics": [TRANSFER, "x", "y"], "data": "not hex"})
    serve(H(41), record(), weird, recv=H(2))
    check_("logs that are not well-formed transfers are skipped, not trusted", J(c.rule(H(41)))["verdict"] == "DELIVERED" and J(c.verdict(H(41)))["received"] == "9000000")

    print("\nconsensus")
    m2, gl2 = load()
    c2 = fresh(m2)
    w2 = gl2.nondet.web
    w2.lifi[H(50)] = (200, record())
    flip = {"n": 0}
    real_post = w2.post

    def flaky(url, body=b"", headers=None):
        flip["n"] += 1
        w2.receipts[(url, H(2))] = receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 5108719 if flip["n"] <= 2 else 1)])
        return real_post(url, body, headers)
    w2.post = flaky
    check_("a validator that reads a different receipt than the leader fails the round", fails(lambda: c2.rule(H(50))) and J(c2.verdict(H(50)))["exists"] is False)

    print("\na leader that keeps the verdict but changes what is stored")
    m3, gl3 = load()
    gl3.nondet.web.lifi[H(60)] = (200, record())
    for u in (A, B):
        gl3.nondet.web.receipts[(u, H(2))] = receipt([(USDC_ARB, "0x" + "cc" * 20, BOB, 5108719)])
    honest = m3.check(H(60))
    real = gl3.vm.run_nondet

    def lying(change, redigest):
        def round_(lead, agree):
            told = change(dict(lead()))
            if redigest:
                told["evidence"] = m3.evidence(H(60), told)
            if not agree(gl3.vm.Return(told)):
                raise RoundFailed("validators did not agree")
            return told
        return round_

    for label, change in (("the amount received", lambda r: dict(r, received=str(int(r["received"]) * 10))),
                          ("the quoted minimum", lambda r: dict(r, promised_min="1")),
                          ("the recipient", lambda r: dict(r, to=ALICE)),
                          ("the token", lambda r: dict(r, token="0x" + "dd" * 20)),
                          ("the chain", lambda r: dict(r, chain=56)),
                          ("the receiving transaction", lambda r: dict(r, receiving_tx=H(3))),
                          ("LI.FI's status", lambda r: dict(r, lifi_substatus="PARTIAL")),
                          ("the stated reason", lambda r: dict(r, why="paid in full")),
                          ("an extra field", lambda r: dict(r, refund_to=ALICE))):
        for redigest in (False, True):
            c3 = fresh(m3)
            gl3.vm.run_nondet = lying(change, redigest)
            refused = fails(lambda: c3.rule(H(60)))
            gl3.vm.run_nondet = real
            check_("a DELIVERED leader changing " + label + (", with a digest recomputed to match," if redigest else " under the honest digest")
                   + " is voted down and nothing is stored", refused and J(c3.verdict(H(60)))["exists"] is False)
    c3 = fresh(m3)
    stored = J(c3.rule(H(60))) and J(c3.verdict(H(60)))
    check_("an honest leader's ruling is stored, and its digest is recomputable from the stored fields",
           stored["verdict"] == "DELIVERED" and m3.evidence(H(60), {k: v for k, v in stored.items() if k not in ("tx", "ruled_at", "by", "sources")}) == honest["evidence"])

    pol = J(c.policy())
    check_("the policy names both sources and says no model is asked", "LI.FI" in pol["promise"] and "two independent RPCs" in pol["delivery"] and pol["model"].startswith("none"))
    pg = J(c.page(0, 3))
    check_("the page lists newest rulings first", pg["total"] == len(c.ids) and pg["items"][0]["tx"] == c.ids[-1])


LIVE = [
    ("Base -> Arbitrum, Layerswap", "0xfdd076c93d0659d442df7f707f722eac6554c911f3773ca0a5ad3338a93c2355", "DELIVERED"),
    ("BSC -> Ethereum, LI.FI Intents", "0xe8aaa65155d5093fd722f1e9499769ce476ca8bc87734eef520f07629394d06c", "DELIVERED"),
    ("BSC, LI.FI Intents, refunded", "0x27d72c6c1340e950869188846f8c5a67dc7bd341c4c23289dfe9db1953e115f9", "REFUNDED"),
    ("a hash LI.FI never saw", "0x" + "ab" * 32, "PENDING"),
]


def live():
    module, gl = load(live=True)
    for label, tx, want in LIVE:
        got = module.check(tx)
        check_(label + ": " + got.get("verdict") + " (" + str(got.get("why", ""))[:110] + ")", got.get("verdict") == want)


if __name__ == "__main__":
    if "--live" in sys.argv:
        live()
    else:
        unit()
    failed = [l for l, ok in RESULTS if not ok]
    print("\n%d checks, %d failed" % (len(RESULTS), len(failed)))
    sys.exit(1 if failed else 0)
