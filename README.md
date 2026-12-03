# Landfall

**Internet Court rulings on LI.FI cross-chain transfers. Give it the hash that started a transfer: it holds LI.FI's own
quote against the destination chain's receipt, read from two independent RPCs, and rules DELIVERED, SHORT,
WRONG_TOKEN, REFUNDED or NOT_DELIVERED.**

An Intelligent Contract primitive, built with **LI.FI** in mind. Internet Court · GenLayer · LI.FI.

An agent pays across chains through LI.FI and the other side says the money never arrived, or arrived short. Today the
only record of what happened is LI.FI's status page, and nothing on chain can read it, so a contract that waits on a
cross-chain payment has to take somebody's word. Landfall turns that record into a ruling other contracts can gate on.

- **The court (GenLayer Bradbury):** [`0x4ADBbA94778Dc2eee200021300fCD405b9CBa391`](https://scan.bradbury.genlayer.com/address/0x4ADBbA94778Dc2eee200021300fCD405b9CBa391)
- **Moved to Bradbury Phase 3 on 2026-11-26.** GenLayer moved its testnet to Phase 3 on 2026-11-25, and courts on Phase 2
  can no longer give new rulings. The court was deployed again with the same code (only the runner line changed) and
  proven again. The Phase 2 address is kept in `deployment.json` (`previous`), its proof in `results/phase2/`.
  On the way, BSC's second RPC changed: publicnode began refusing receipts older than a few days without a paid token,
  so a BSC refund could no longer be read. It is now Bware Labs' public endpoint; the first Phase 3 court is kept in
  `previous` and `results/phase3_first/`.
- **Every stored field bound, 2026-12-04.** The court before this one (`0x020892a2...`) had its validators compare only
  the verdict and the evidence digest, so a leader could keep both while changing `received`, `promised_min` or the
  recipient. Validators now compare the whole ruling with their own reading, the digest covers every field, and the
  contract checks the agreed ruling against it before storing. It was deployed again and proven again; the earlier
  court and its proof are kept in `previous` and `results/before_binding/`.
- **Skill:** [`SKILL.md`](SKILL.md)

```text
anybody ──rule(source tx hash)──▶ Landfall (GenLayer)
            ├─ the promise:  li.quest/v1/status?txHash=…   quoted chain, token, recipient, toAmountMin, receiving tx
            └─ the delivery: eth_getTransactionReceipt(receiving tx) on that chain, from two independent RPCs
         every validator repeats both reads and must reach the same ruling, field for field
other contracts ──verdict(tx) / delivered(tx)──▶ the stored ruling
```

## How it rules

`rule(tx_hash)` is open to anybody and takes nothing but the hash of the transaction that started the transfer.

| Verdict | When |
|---|---|
| `DELIVERED` | the recipient got at least LI.FI's quoted `toAmountMin` of the quoted token on the quoted chain |
| `SHORT` | the recipient got the quoted token, but less than `toAmountMin` |
| `WRONG_TOKEN` | the recipient got something, but not the quoted token |
| `REFUNDED` | LI.FI refunded the transfer and the refund receipt shows the sender paid back |
| `NOT_DELIVERED` | LI.FI records a failure, or reports a delivery the destination chain does not show |

No ruling is stored, and the same call can be made again later, when the transfer is still in flight (`PENDING`), when
the court cannot check it (`UNCHECKABLE`: a chain it does not read, a native-coin delivery, no `toAmountMin`), when the
two RPCs disagree (`SPLIT`), or when a source cannot be read (`UNREADABLE`).

**No model is asked anything.** The verdict is arithmetic over two sources nobody in the dispute controls, summed in
code from the receipt's ERC-20 `Transfer` events, and every validator must reach the same ruling, field for field: verdict, recipient, token, amount received,
quoted minimum and reason, with an evidence digest over all of them.

Chains read: Ethereum, Optimism, BSC, Polygon, Base and Arbitrum, each through two RPC operators.

## Why it holds

- **Only the hash's own record counts.** LI.FI also answers for its own transaction ids, with a transfer the queried
  hash did not start. Landfall accepts a record only if its `sending.txHash` is the hash asked about; proven on chain.
- **The promise is LI.FI's, the delivery is the chain's.** Neither party supplies an amount, a token or a receipt.
- **One bad RPC cannot decide a case.** Both RPCs must show the same receipt, or there is no ruling.
- **A missing receipt is not a failure.** A pruned or lagging free RPC is not evidence, so a delivery LI.FI names but the
  chain does not show yet is `PENDING`, never `NOT_DELIVERED`.
- **A ruling is final.** Asking again about a ruled transfer changes nothing.
- **Every stored field is agreed, not only the verdict.** Each validator compares the leader's whole ruling with its
  own reading, the digest covers every field, and the contract checks the agreed ruling against it before storing. A
  leader that keeps DELIVERED and its digest but changes `received`, `promised_min` or the recipient is voted down; the
  unit tests try each field.
- **Anyone can recheck it.** Each ruling stores the sources it read and an evidence digest of the whole ruling.

## Proven on Bradbury, with real mainnet transfers

`scripts/prove.mjs`, with every transaction in `results/proof.json`. pchg, a stranger to every transfer, asks the court.

| Case | Source tx | Court (Bradbury) | Verdict |
|---|---|---|---|
| Base to Arbitrum USDC, via Layerswap | [`0xfdd076c9`](https://basescan.org/tx/0xfdd076c93d0659d442df7f707f722eac6554c911f3773ca0a5ad3338a93c2355) | [`0x1f0db09d`](https://scan.bradbury.genlayer.com/tx/0x1f0db09d1e53542c270522a53226438b1e3697bcaad2f6202b5c7102b6b6f9fb) | **DELIVERED**: 5.108719 USDC against a 5.059658 minimum |
| BSC to Ethereum USDT, via LI.FI Intents | [`0xe8aaa651`](https://bscscan.com/tx/0xe8aaa65155d5093fd722f1e9499769ce476ca8bc87734eef520f07629394d06c) | [`0x8cd40eaa`](https://scan.bradbury.genlayer.com/tx/0x8cd40eaa0f4515df8362104e5f49b793b1f11a87c345fb285c82ad03484c22fa) | **DELIVERED**: 501.013527 USDT against a 496.003392 minimum |
| a BSC transfer LI.FI refunded | [`0x27d72c6c`](https://bscscan.com/tx/0x27d72c6c1340e950869188846f8c5a67dc7bd341c4c23289dfe9db1953e115f9) | [`0xe92f70cd`](https://scan.bradbury.genlayer.com/tx/0xe92f70cdce1450b439c0efbf93dcbd033b977c75481d0c25d47c71345ede9cf6) | **REFUNDED**: the refund receipt pays the sender back |
| a hash LI.FI never saw | | [`0x782c988e`](https://scan.bradbury.genlayer.com/tx/0x782c988e1201b75eb3c925c29e2a1f4d403c2de9aff616c87df0685de95c5eb7) | nothing stored |
| a LI.FI transaction id, answered with a transfer it did not start | | [`0xb621d215`](https://scan.bradbury.genlayer.com/tx/0xb621d2157af453c7848e50d8b8ff563795b718e7d766ee174d243f92a1ea2531) | nothing stored |
| asking again about a ruled transfer | | [`0xfef9e9a3`](https://scan.bradbury.genlayer.com/tx/0xfef9e9a3264bf5c00fb4c8fca3525203aafc4220668f81b1bdbdde190e2d2319) | the ruling stays as it was |

Around them: `delivered()` is true for the DELIVERED transfer and false for the refunded one and for one never ruled;
the ruling records LI.FI's quoted minimum, what arrived and both RPCs it read; it carries an evidence digest of the whole ruling; and
the court lists exactly the three rulings. All 12 checks pass.

`node scripts/verify.mjs` needs no keys: it compares the deployed source with `contracts/landfall.py` byte for byte
(MATCH) and reads the status of every transaction above.

## Tests

`python tests/landfall_rules.py`: 51 checks through the real contract code against a stub of the runtime that serves
LI.FI records and receipts, covering every verdict and every no-ruling state, the foreign-record trap, RPCs that
disagree, missing receipts, native coins, refunds that pay nothing, a validator that reads a different receipt from
the leader, finality and paging, and a leader that keeps DELIVERED and its digest (or a digest recomputed to
match) while changing the amount received, the quoted minimum, the recipient, the token, the chain, the receiving
transaction, LI.FI's status or the reason, or adding a field: each is voted down and nothing is stored, while an honest
ruling stores and its digest recomputes from the stored fields. `python tests/landfall_rules.py --live` runs the same code against the real LI.FI API
and the real RPCs.

## Use it from another contract

```python
ruling = json.loads(gl.contract.get_at(gl.Address(LANDFALL)).view().verdict(source_tx_hash))
if ruling.get("verdict") == "DELIVERED":
    ...  # release, credit, or close the order
```

`delivered(tx)` is the one-line gate: true only for a final DELIVERED ruling.

## Reproduce

```bash
npm install
python tests/landfall_rules.py
node scripts/verify.mjs
```

## Where it stops, plainly

- It reads ERC-20 deliveries. A native-coin delivery moves by internal calls a receipt does not show, so it is
  `UNCHECKABLE`, not guessed.
- It reads the six chains above. A transfer to any other chain is `UNCHECKABLE` until a reader for it is added.
- LI.FI's status record is the promise. If LI.FI's record itself were wrong about the quote, the ruling would hold the
  delivery to that wrong quote; the receipt side is checked on chain.
- It rules on a transfer; it does not move money. Escrows and agents gate on `verdict()` and `delivered()`.

## Licence

MIT.
