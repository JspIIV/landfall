# v0.4.0
# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }
"""Landfall: Internet Court rulings on LI.FI cross-chain transfers.

An agent pays across chains through LI.FI and the other side says the money never arrived, or arrived short. Today the
only record of what happened is LI.FI's own status page, and nothing on chain can read it. Landfall makes it a ruling.

rule(tx_hash), open to anybody, takes nothing but the hash of the transaction that started the transfer. Everything
else comes from sources nobody in the dispute controls:

  the promise   LI.FI's status record of that transaction: the quote the sender accepted (destination chain, token,
                recipient and toAmountMin, the least LI.FI said would arrive), the status, and the receiving transaction
  the delivery  the receiving transaction's receipt on its own chain, read from two independent public RPCs that must
                agree, and summed in code from its ERC-20 Transfer events

and rules:

  DELIVERED      the recipient got at least toAmountMin of the quoted token on the quoted chain
  SHORT          the recipient got the quoted token, but less than toAmountMin
  WRONG_TOKEN    the recipient got something, but not the quoted token
  REFUNDED       LI.FI refunded the transfer and the refund receipt shows the sender paid back on the source chain
  NOT_DELIVERED  LI.FI records a failure, or reports a delivery the destination chain does not show

A transfer still in flight, one LI.FI does not know, a chain the court does not read, a native-coin delivery (moved
by internal calls a receipt does not show), or two RPCs that disagree: no ruling, and the same call can be made again.

No model is asked anything: the verdict is arithmetic over two independent sources, agreed by every validator. Other
contracts read it with verdict(tx_hash).
"""

import genlayer as gl
import hashlib
import json
import re

LIFI_STATUS = "https://li.quest/v1/status?txHash="
# chain id -> (name, first RPC, second RPC): two operators, so one bad answer cannot decide a case.
CHAINS = {
    1: ("ethereum", "https://ethereum-rpc.publicnode.com", "https://eth.drpc.org"),
    10: ("optimism", "https://mainnet.optimism.io", "https://optimism.drpc.org"),
    56: ("bsc", "https://bsc-dataseed.bnbchain.org", "https://bsc-mainnet.public.blastapi.io"),
    137: ("polygon", "https://polygon.drpc.org", "https://1rpc.io/matic"),
    8453: ("base", "https://mainnet.base.org", "https://base.drpc.org"),
    42161: ("arbitrum", "https://arb1.arbitrum.io/rpc", "https://arbitrum.drpc.org"),
}
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
NATIVE = ("0x0000000000000000000000000000000000000000", "0xeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee")

DELIVERED, SHORT, WRONG_TOKEN, REFUNDED, NOT_DELIVERED = "DELIVERED", "SHORT", "WRONG_TOKEN", "REFUNDED", "NOT_DELIVERED"
FINAL = (DELIVERED, SHORT, WRONG_TOKEN, REFUNDED, NOT_DELIVERED)
PENDING, UNCHECKABLE, SPLIT, UNREADABLE = "PENDING", "UNCHECKABLE", "SPLIT", "UNREADABLE"

HASH = re.compile(r"^0x[0-9a-f]{64}$")
ADDR = re.compile(r"^0x[0-9a-f]{40}$")


def _now() -> int:
    from datetime import datetime, timezone
    return int(datetime.now(timezone.utc).timestamp())


def _b(value) -> bytes:
    return bytes(value) if isinstance(value, (bytes, bytearray, memoryview)) else str(value).encode("utf-8")


def _json(res):
    """(status, parsed JSON or None)."""
    status = int(getattr(res, "status", 0) or 0)
    try:
        return status, json.loads(_b(getattr(res, "body", b"") or b"").decode("utf-8"))
    except Exception:
        return status, None


def tx_of(text) -> str:
    t = str(text if text is not None else "").strip().lower()
    return t if HASH.match(t) else ""


def addr_of(text) -> str:
    t = str(text if text is not None else "").strip().lower()
    return t if ADDR.match(t) else ""


def _int(text) -> int:
    try:
        v = int(str(text).strip())
        return v if v >= 0 else -1
    except Exception:
        return -1


# ------------------------------------------------------------------ the promise: LI.FI's own record

def read_lifi(doc) -> dict:
    """What LI.FI's status record says, in the fields the court needs. Missing promise fields stay empty."""
    if not isinstance(doc, dict):
        return {"status": UNREADABLE}
    status = str(doc.get("status", "")).upper()
    sub = str(doc.get("substatus", "")).upper()
    sending = doc.get("sending") if isinstance(doc.get("sending"), dict) else {}
    receiving = doc.get("receiving") if isinstance(doc.get("receiving"), dict) else {}
    quote = doc.get("quote") if isinstance(doc.get("quote"), dict) else {}
    action = quote.get("action") if isinstance(quote.get("action"), dict) else {}
    estimate = quote.get("estimate") if isinstance(quote.get("estimate"), dict) else {}
    to_token = action.get("toToken") if isinstance(action.get("toToken"), dict) else {}
    rtoken = receiving.get("token") if isinstance(receiving.get("token"), dict) else {}
    stoken = sending.get("token") if isinstance(sending.get("token"), dict) else {}
    return {
        "status": status, "substatus": sub, "tool": str(doc.get("tool", ""))[:40],
        "from": addr_of(doc.get("fromAddress")), "source_tx": tx_of(sending.get("txHash")),
        "source_chain": _int(sending.get("chainId")), "source_token": addr_of(stoken.get("address")),
        "promised_chain": _int(action.get("toChainId", receiving.get("chainId"))),
        "promised_token": addr_of(to_token.get("address")),
        "promised_to": addr_of(action.get("toAddress") or doc.get("toAddress")),
        "promised_min": _int(estimate.get("toAmountMin")),
        "symbol": str(to_token.get("symbol", ""))[:20], "decimals": _int(to_token.get("decimals")),
        "receiving_tx": tx_of(receiving.get("txHash")), "receiving_chain": _int(receiving.get("chainId")),
        "receiving_token": addr_of(rtoken.get("address")), "receiving_amount": _int(receiving.get("amount")),
    }


def fetch_lifi(tx: str) -> dict:
    try:
        status, doc = _json(gl.nondet.web.get(LIFI_STATUS + tx))
    except Exception:
        return {"status": UNREADABLE}
    if status == 404 or (isinstance(doc, dict) and str(doc.get("status", "")).upper() == "NOT_FOUND"):
        return {"status": "NOT_FOUND"}
    if status >= 400 or doc is None:
        return {"status": UNREADABLE}
    facts = read_lifi(doc)
    # LI.FI also answers for its own transaction ids: only a record that this hash started is about this hash.
    if facts.get("source_tx") != tx:
        return {"status": "NOT_FOUND"}
    return facts


# ------------------------------------------------------------------ the delivery: the receipt, from two RPCs

def read_receipt(receipt) -> dict:
    """{found, ok, transfers: [(token, from, to, amount)]} from an eth_getTransactionReceipt result."""
    if not isinstance(receipt, dict):
        return {"found": False}
    out = []
    for log in receipt.get("logs") or []:
        topics = log.get("topics") or [] if isinstance(log, dict) else []
        if len(topics) == 3 and str(topics[0]).lower() == TRANSFER:
            try:
                amount = int(str(log.get("data", "0x0")), 16)
            except Exception:
                continue
            out.append((addr_of(log.get("address")), "0x" + str(topics[1]).lower()[-40:], "0x" + str(topics[2]).lower()[-40:], amount))
    return {"found": True, "ok": str(receipt.get("status", "")).lower() == "0x1", "transfers": out}


def fetch_receipt(url: str, tx: str):
    payload = {"jsonrpc": "2.0", "id": 1, "method": "eth_getTransactionReceipt", "params": [tx]}
    try:
        status, doc = _json(gl.nondet.web.post(url, body=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}))
    except Exception:
        return None
    if status >= 400 or not isinstance(doc, dict) or "error" in doc:
        return None
    return read_receipt(doc.get("result"))


def paid(receipt: dict, token: str, to: str) -> int:
    return sum(a for t, _, r, a in receipt.get("transfers", []) if t == token and r == to)


def paid_any(receipt: dict, to: str) -> list:
    return sorted({t for t, _, r, a in receipt.get("transfers", []) if r == to and a > 0})


def judge(lifi: dict, first, second) -> dict:
    """The verdict from LI.FI's record and the two receipts. Pure: unit tested."""
    status, sub = lifi.get("status"), lifi.get("substatus")
    if status in ("NOT_FOUND", "PENDING", "INVALID", ""):
        return {"verdict": PENDING, "why": "LI.FI does not record this transfer as finished (" + (status or "no status") + ")."}
    if status == UNREADABLE:
        return {"verdict": UNREADABLE}
    if status == "FAILED":
        return {"verdict": NOT_DELIVERED, "why": "LI.FI records the transfer as failed (" + (sub or "no substatus") + ")."}
    if status != "DONE":
        return {"verdict": PENDING, "why": "LI.FI reports an unknown status " + repr(status) + "."}

    refund = sub == "REFUNDED"
    chain = lifi["receiving_chain"] if refund else lifi["promised_chain"]
    token = lifi["receiving_token"] if refund else lifi["promised_token"]
    to = lifi["from"] if refund else lifi["promised_to"]
    if chain not in CHAINS:
        return {"verdict": UNCHECKABLE, "why": "the court reads no chain with id " + str(chain) + "."}
    if not token or not to or not lifi["receiving_tx"]:
        return {"verdict": UNCHECKABLE, "why": "LI.FI's record names no token, recipient or receiving transaction to check."}
    if token in NATIVE:
        return {"verdict": UNCHECKABLE, "why": "a native-coin delivery moves by internal calls that a receipt does not show."}
    if not refund and (lifi["promised_min"] < 0 or lifi["receiving_chain"] != chain):
        if lifi["receiving_chain"] != chain and lifi["receiving_chain"] > 0:
            return {"verdict": NOT_DELIVERED, "why": "LI.FI's receiving transaction is on chain " + str(lifi["receiving_chain"]) + ", not the quoted chain " + str(chain) + "."}
        return {"verdict": UNCHECKABLE, "why": "LI.FI's record holds no toAmountMin to hold the delivery to."}

    if first is None or second is None:
        return {"verdict": UNREADABLE}
    seen = []
    for r in (first, second):
        seen.append((bool(r.get("found")), bool(r.get("ok")), paid(r, token, to), tuple(paid_any(r, to))))
    if seen[0] != seen[1]:
        return {"verdict": SPLIT, "why": "the two RPCs do not show the same receipt yet."}
    found, ok, got, anything = seen[0]
    base = {"chain": chain, "token": token, "to": to, "received": str(got), "receiving_tx": lifi["receiving_tx"]}

    if refund:
        if not found:
            return dict(base, verdict=PENDING, why="the source chain does not show the refund transaction LI.FI names yet; ask again later.")
        if ok and got > 0:
            return dict(base, verdict=REFUNDED, why="LI.FI refunded the transfer and the refund receipt shows " + str(got) + " paid back to the sender.")
        return dict(base, verdict=NOT_DELIVERED, why="LI.FI calls the transfer refunded, but the refund receipt shows nothing paid back to the sender.")
    if not found:
        return dict(base, verdict=PENDING, why="the destination chain does not show the receiving transaction LI.FI names; a pruned or lagging node is not evidence, so ask again later.")
    if not ok:
        return dict(base, verdict=NOT_DELIVERED, why="LI.FI reports a delivery, but the receiving transaction reverted on the destination chain.")
    promised = lifi["promised_min"]
    base["promised_min"] = str(promised)
    if got >= promised and got > 0:
        return dict(base, verdict=DELIVERED, why="The recipient received " + str(got) + " of the quoted token, at least the " + str(promised) + " LI.FI quoted as the minimum.")
    if got > 0:
        return dict(base, verdict=SHORT, why="The recipient received " + str(got) + " of the quoted token, less than the " + str(promised) + " LI.FI quoted as the minimum.")
    if anything:
        return dict(base, verdict=WRONG_TOKEN, why="The recipient received " + ", ".join(anything) + ", not the quoted token.")
    return dict(base, verdict=NOT_DELIVERED, why="LI.FI reports a delivery, but the receiving transaction pays the recipient nothing.")


def evidence(tx: str, got: dict) -> str:
    """A digest of the whole ruling, every field but the digest itself: anyone can recompute it from the stored ruling,
    and from LI.FI and the two chains."""
    body = {k: v for k, v in got.items() if k != "evidence"}
    return hashlib.sha256(json.dumps({"tx": tx, "ruling": body}, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def check(tx: str) -> dict:
    """LI.FI's record, then the receipt from both RPCs of the chain it names. One deterministic answer per round."""
    lifi = fetch_lifi(tx)
    first = second = None
    if lifi.get("status") == "DONE":
        refund = lifi.get("substatus") == "REFUNDED"
        chain = lifi.get("receiving_chain") if refund else lifi.get("promised_chain")
        if chain in CHAINS and lifi.get("receiving_tx"):
            _, a, b = CHAINS[chain]
            first, second = fetch_receipt(a, lifi["receiving_tx"]), fetch_receipt(b, lifi["receiving_tx"])
    got = judge(lifi, first, second)
    got["lifi_status"] = lifi.get("status", "")
    got["lifi_substatus"] = lifi.get("substatus", "")
    got["tool"] = lifi.get("tool", "")
    got["symbol"] = lifi.get("symbol", "")
    got["decimals"] = lifi.get("decimals", -1)
    got["evidence"] = evidence(tx, got)
    return got


class Landfall(gl.contract.Contract):
    # source tx hash -> ruling JSON
    rulings: gl.storage.TreeMap[str, str]
    ids: gl.storage.DynArray[str]

    def __init__(self) -> None:
        pass

    @gl.public.write
    def rule(self, tx_hash: str) -> str:
        """Rule on the LI.FI transfer that tx_hash started. Open to anybody; a final ruling is never changed."""
        tx = tx_of(tx_hash)
        if not tx:
            return json.dumps({"ok": False, "error": "give the source transaction hash as 0x and 64 hex characters"})
        if self.rulings.get(tx, None) is not None:
            return json.dumps({"ok": False, "error": "the court has already ruled on this transfer"})

        def lead() -> dict:
            return check(tx)

        def agree(leaders_res) -> bool:
            if not isinstance(leaders_res, gl.vm.Return) or not isinstance(leaders_res.calldata, dict):
                return False
            # Every field of a ruling is read from LI.FI and the chain and computed in code, so a validator checks all
            # of them against its own reading: the recipient, the token, the amount received, the quoted minimum and
            # the reason, not only the verdict. A leader that keeps the right verdict and digest but changes any of
            # them is voted down.
            return check(tx) == leaders_res.calldata

        got = gl.vm.run_nondet(lead, agree)
        verdict = str(got.get("verdict", "")) if isinstance(got, dict) else ""
        if verdict in FINAL and got.get("evidence") != evidence(tx, got):
            return json.dumps({"ok": False, "verdict": UNREADABLE, "error": "the agreed ruling does not match its own digest; nothing changed."})
        if verdict not in FINAL:
            if verdict in (PENDING, UNCHECKABLE, SPLIT):
                return json.dumps({"ok": False, "verdict": verdict, "error": str(got.get("why", "")) + " Nothing changed; ask again later."})
            return json.dumps({"ok": False, "verdict": verdict, "error": "LI.FI or the destination chain could not be read; nothing changed."})

        record = dict(got)
        record.update({"tx": tx, "ruled_at": _now(), "by": gl.message.sender_address.as_hex.lower(),
                       "sources": {"promise": LIFI_STATUS + tx,
                                   "delivery": list(CHAINS[int(got.get("chain"))][1:]) if got.get("chain") in CHAINS else []}})
        self.ids.append(tx)
        self.rulings[tx] = json.dumps(record)
        return json.dumps({"ok": True, "verdict": verdict, "why": got.get("why", ""), "evidence": got.get("evidence", "")})

    # ------------------------------------------------------------------ reads

    @gl.public.view
    def verdict(self, tx_hash: str) -> str:
        """The ruling on a transfer, or {"exists": false}. What other contracts gate on."""
        stored = self.rulings.get(tx_of(tx_hash), None)
        return stored if stored is not None else json.dumps({"exists": False})

    @gl.public.view
    def delivered(self, tx_hash: str) -> bool:
        """True only for a final DELIVERED ruling."""
        stored = self.rulings.get(tx_of(tx_hash), None)
        return stored is not None and json.loads(stored).get("verdict") == DELIVERED

    @gl.public.view
    def policy(self) -> str:
        return json.dumps({
            "promise": "LI.FI's status record of the source transaction: the quoted chain, token, recipient and toAmountMin",
            "delivery": "the receiving transaction's receipt, from two independent RPCs that must agree, summed from ERC-20 Transfer events",
            "verdicts": list(FINAL), "no_ruling": [PENDING, UNCHECKABLE, SPLIT, UNREADABLE],
            "chains": {str(k): v[0] for k, v in CHAINS.items()}, "model": "none: every verdict is arithmetic over the sources",
        })

    @gl.public.view
    def page(self, start: int, count: int) -> str:
        total = len(self.ids)
        begin = max(0, int(start))
        want = min(50, max(1, int(count)))
        out = []
        pos = total - 1 - begin
        while pos >= 0 and len(out) < want:
            out.append(json.loads(self.rulings[self.ids[pos]]))
            pos -= 1
        return json.dumps({"total": total, "items": out})
