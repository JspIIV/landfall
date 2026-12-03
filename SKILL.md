---
name: landfall-lifi-transfer-rulings
description: Get an Internet Court ruling on whether a LI.FI cross-chain transfer actually landed, from nothing but the source transaction hash. GenLayer validators hold LI.FI's own quote against the destination chain's receipt, read from two independent RPCs, and rule DELIVERED, SHORT, WRONG_TOKEN, REFUNDED or NOT_DELIVERED. Use when an agent, escrow or app must settle on a cross-chain payment without trusting either party's word.
---

# Landfall: Internet Court rulings on LI.FI transfers

## Deployed on GenLayer Bradbury Phase 3

| Contract | Address | Source |
|---|---|---|
| Landfall (Intelligent Contract, the court) | `0x4ADBbA94778Dc2eee200021300fCD405b9CBa391` | `contracts/landfall.py` |

RPC: `https://rpc.bradbury.genlayer.com` (genlayer-js 2.1.0; reads only, sends go to `https://rpc.testnet-chain.genlayer.com`). A ruling is final about half an hour after its round. Explorer: `https://scan.bradbury.genlayer.com`.

## Workflow

1. **The transfer happens through LI.FI** on one of: Ethereum (1), Optimism (10), BSC (56), Polygon (137), Base (8453),
   Arbitrum (42161), delivering an ERC-20.
2. **Anybody asks the court** with the source transaction hash:
   ```js
   const fee = await fees(client);   // see scripts/net.mjs
   await client.writeContract({ address: LANDFALL, functionName: 'rule', args: [sourceTxHash], fees: fee });
   ```
   If the answer is `PENDING`, `UNCHECKABLE`, `SPLIT` or `UNREADABLE`, nothing was stored: ask again later.
3. **Gate on the ruling:**
   ```js
   const ok = await client.readContract({ address: LANDFALL, functionName: 'delivered', args: [sourceTxHash] });
   const ruling = JSON.parse(await client.readContract({ address: LANDFALL, functionName: 'verdict', args: [sourceTxHash] }));
   ```
   From another Intelligent Contract:
   ```python
   ruling = json.loads(gl.contract.get_at(gl.Address(LANDFALL)).view().verdict(source_tx_hash))
   ```

## Ruling payload (`verdict(tx)`)

| Field | Meaning |
|---|---|
| `verdict` | `DELIVERED`, `SHORT`, `WRONG_TOKEN`, `REFUNDED` or `NOT_DELIVERED`; `{"exists": false}` if never ruled |
| `promised_min`, `received` | LI.FI's quoted `toAmountMin` and what the receipt paid the recipient, in token units |
| `chain`, `token`, `to`, `receiving_tx` | where the court looked |
| `lifi_status`, `lifi_substatus`, `tool` | LI.FI's own record |
| `evidence` | sha256 over the facts the round agreed; anyone can recompute it |
| `sources` | the LI.FI status URL and both RPCs read |
| `why` | a plain sentence |

## Limits

- ERC-20 deliveries only; a native-coin delivery is `UNCHECKABLE`.
- Six chains; others are `UNCHECKABLE`.
- A ruling is final and is never changed.
- The court rules; it moves no money. Settle in your own contract on `delivered()`.
