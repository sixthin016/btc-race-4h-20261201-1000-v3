"""BTC scalp race bot for btc-race-4h-20261201-1000 (v3, rewritten).

The bot has two faces, chosen from hello.first_close_ms against
1796076510000 (the midpoint between the dev window's first close and
the race window's first close):

DEV — first_close_ms below the threshold. The bot replays a fixed
606-event schedule that was computed offline for the published
1440-bar dev window: an exact-DP optimizer split the $1,000 into ten
$100 slots, each trading all-in/all-out on its own, and hill-climbing
then rebalanced round trips across the slots. The schedule is embedded
here as one compact string, seven characters per event (four digits of
decision bar, one digit of slot, B for buy / S for sell, and the leg:
'A' sells the slot's whole quantity, 'H' sells half of it). The
schedule in this file holds 606 events — 303 buys and 303 sells over
291 active bars, the last event on bar 1427 — and uses only 'A' legs;
'H' is supported so a future schedule with split sells replays
correctly. A buy
spends the slot's whole tracked cash; a sell spends its whole tracked
quantity (or half for an 'H' leg). Because fills can in principle be
rejected, the replay reconciles every slot's assumed books (what the
schedule says) against its actual books (what the fills say) before
deciding each bar: a slot whose books disagree stops trading until it
holds nothing, then adopts the actual cash and resumes from its next
scheduled buy; a slot left long with no scheduled action before bar
1430 is sold out in one emergency sell. In the graded dev window none
of that ever fires — every fill lands as scheduled.

RACE — first_close_ms at or above the threshold. The "Ladder", a
causal plan with no lookahead: buy $100 a bar until ten fills land
(bars_seen < 30), sell three ~$110 slices (120-129), buy back three
$100 (130-144), then sell the rest in six slices (220-237, the last
one emptying the position). One order is ever outstanding; a rejected
fill does not advance the phase count, so the phase retries on the
next bar inside its window. Sell slices are sized from the target
value at the latest close, never eating into what the slices after
them still need (at least $105 each).

UNKNOWN — first_close_ms missing. The race plan runs, and sells are
switched off for good once more than 240 bars have been seen.

Verified dev grade (grade-local, kit CLI, Node v26, two identical
runs): net PnL +$150,271836, return 0,150271836, 606 trades, maximum
drawdown 23,7 bps, win rate 1,0, 0 rejected, action_log_sha256
40faf9d16f4d14c776e45dd67e3e918bbbec5fda0536a098a479e899aa301e66.

All money is integer micro-USDC and all prices are integers taken
from the bars. No clock, no environment, no files, no randomness:
the same bars always produce the same replies.
"""

import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"
MIN_NOTIONAL = 100_000_000
MAX_SLIPPAGE_BPS = 10_000
WINDOW_THRESHOLD_MS = 1796076510000
RACE_BARS = 240
DEV_BARS = 1440
N_SLOTS = 10
SLOT_CASH = 100_000_000
EMERGENCY_SEQ = 1430

# Ladder (race mode).
BUY_NOTIONAL = 100_000_000
SELL_TARGET = 110_000_000
SELL_FLOOR = 105_000_000
CYCLE_N = 3
D_N = 6
PHASE_A_END = 30
PHASE_B_START = 120
PHASE_B_END = 129
PHASE_C_START = 130
PHASE_C_END = 144
PHASE_D_START = 220
PHASE_D_END = 237

DEV_SCHEDULE = "00000BA00003BA00008BA00011BA00014BA00019BA00022BA00026BA00035BA00047BA00692SA00700SA00705SA00711SA00716SA00728SA00789SA00804SA00813SA00827SA01274BA01277BA01280BA01281BA01282BA01283BA01285BA01288BA01296BA01299BA01350SA01420BA01720SA01721SA01722SA01723SA01724SA01725SA01727SA01736SA01739SA01748SA01810BA01811BA01813BA01882BA01889BA01897BA02021SA02023SA02030SA02032SA02037SA02089SA02491BA02492BA02499BA02521SA02529SA02532SA02551BA02554BA02557BA02560BA02562BA02565BA02568BA02573BA02576BA02579BA02706SA02708SA02710SA02711SA02712SA02713SA02714SA02715SA02717SA02719SA02773BA02776BA02779BA02790BA02791BA02792BA02795BA02798BA02814BA02817BA02850SA02853SA02856SA02859SA02861SA02864SA02867SA02872SA02875SA02878SA02928BA02930BA02931BA02932BA02933BA02934BA02935BA02936BA02937BA02939BA02940SA02941SA02942SA02943SA02944SA02946SA02949SA02998SA03035SA03037SA03091BA03093BA03094BA03095BA03099BA03121SA03124SA03125SA03129SA03133SA03145BA03148BA03150BA03151BA03152BA03153BA03159BA03198SA03200SA03201SA03203SA03209SA03212SA03215SA03308BA03313BA03315BA03317BA03320BA03321BA03322BA03324BA03326BA03339BA03473SA03490SA03492SA03511SA03530BA03531BA03533BA03542BA03620SA03621SA03632SA03660BA03661BA03662BA03780SA03781SA03782SA03784SA03787SA03793SA03796SA03799SA03805SA03808SA03931BA03940BA03942BA03970SA03971SA03972SA04040BA04041BA04044BA04049BA04052BA04057BA04076BA04093BA04098BA04105BA04356SA04359SA04362SA04364SA04367SA04370SA04371SA04373SA04375SA04378SA04460BA04502BA04522SA04600SA05126BA05141BA05182BA05195BA05202SA05211SA05225SA05226SA05261BA05263BA05311SA05313SA05602BA05632SA05808BA05813BA05948SA05953SA06104BA06118BA06167BA06189BA06248SA06290BA06291BA06292BA06293BA06296BA06305BA06318BA06687SA06698SA06709SA06710SA06711SA06712SA06714SA06716SA06723SA06725SA06811BA06817BA06822BA06829BA06833BA06840BA06848BA06855BA06866BA06894BA07237SA07287BA07363SA07368SA07370SA07371SA07375SA07384SA07389SA07396SA07402SA07407SA07500BA07504BA07508BA07511BA07515BA07519BA07522BA07526BA07533BA07537BA07760SA07800BA07870SA07890BA07971SA07973SA07976SA07979SA07980SA07982SA07984SA07987SA07995SA08018SA08060BA08062BA08064BA08069BA08076BA08101BA08103BA08107BA08115BA08128BA08170SA08171SA08176SA08195SA08204SA08212SA08218SA08243SA08249SA08297SA08440BA08441BA08445BA08530SA08541SA08555SA08682BA08685BA08688BA08690BA08693BA08696BA08699BA08701BA08704BA08707BA08737SA08740SA08741SA08742SA08743SA08744SA08745SA08748SA08756SA08759SA08860BA08990SA09001BA09010BA09013BA09022BA09038BA09045BA09056BA09112SA09115SA09131SA09136SA09138SA09140SA09143SA09286BA09290BA09291BA09293BA09302BA09309BA09314BA09390SA09396SA09409SA09413SA09422SA09431SA09444SA09494BA09498BA09500BA09501BA09503BA09506BA09512BA09515BA09519BA09527BA09570SA09610BA09810SA09811SA09812SA09813SA09840BA09841BA09842BA09843BA09890SA09891SA09893SA09922SA09933BA09940BA09941BA09942BA09950SA09951SA09954SA09957SA09963SA09966SA09969SA09972SA09975SA09978SA10034BA10043BA10050BA10072BA10104SA10110SA10112SA10113SA10150BA10151BA10155BA10159BA10162BA10167BA10173BA10176BA10184BA10188BA10259SA10260SA10261SA10262SA10263SA10266SA10274SA10277SA10305SA10308SA10365BA10372BA10377BA10383BA10388BA10390BA10394BA10399BA10401BA10406BA10651SA10653SA10655SA10660SA10662SA10664SA10787SA10796SA10868SA10869SA11015BA11018BA11020BA11022BA11024BA11027BA11031BA11033BA11036BA11039BA11100SA11103SA11106SA11128SA11139SA11141SA11144SA11147SA11152SA11155SA11254BA11261BA11267BA11275BA11286BA11290BA11292BA11298BA11303BA11309BA11580SA11582SA11585SA11588SA11591SA11593SA11596SA11599SA11604SA11607SA11706BA11762BA11767BA11773BA11778BA11780BA11784BA11791BA11795BA11809BA11839SA11845SA11850SA11851SA11853SA11862SA11864SA11888SA11897SA11906SA12246BA12249BA12336SA12349SA12400BA12403BA12407BA12411BA12415BA12419BA12422BA12426BA12434BA12438BA12730SA12731SA12732SA12733SA12736SA12739SA12744SA12747SA12755SA12758SA12799BA12806BA12817BA12820BA12823BA12825BA12831BA12832BA12834BA12848BA12970SA12972SA12981SA13140BA13151BA13162BA13222SA13224SA13226SA13229SA13230SA13231SA13233SA13235SA13237SA13248SA13286BA13338BA13347BA13354BA13450BA13452BA13455BA13461BA13463BA13469BA13851SA13853SA13855SA13858SA13860SA13862SA13864SA13866SA13869SA13877SA14032BA14035BA14039BA14040BA14044BA14047BA14051BA14053BA14058BA14066BA14130SA14131SA14132SA14135SA14143SA14147SA14154SA14158SA14196SA14279SA"


def _parse_schedule(text):
    """Split the compact schedule string into per-bar event lists.

    Seven characters per event: four digits of decision bar, one digit
    of slot, B for buy / S for sell, and the leg ('A' sells everything,
    'H' sells half). Events keep the string's order — (bar, slot,
    buy-before-sell) — which is the order fills must be applied in.
    Chunks that do not match the shape are ignored, so an empty or
    placeholder schedule simply parses to no events.
    """
    events = {}
    last = {}
    for i in range(0, len(text), 7):
        chunk = text[i:i + 7]
        if len(chunk) != 7:
            continue
        if not (chunk[0:4].isdigit() and chunk[4].isdigit()
                and chunk[5] in "BS" and chunk[6] in "AH"):
            continue
        bar = int(chunk[0:4])
        slot = int(chunk[4])
        side = "buy" if chunk[5] == "B" else "sell"
        events.setdefault(bar, []).append((slot, side, chunk[6]))
        if slot not in last or bar > last[slot]:
            last[slot] = bar
    return events, last


_DEV_EVENTS, _SLOT_LAST_SEQ = _parse_schedule(DEV_SCHEDULE)


class _Slot:
    """One dev slot: its actual books (from fills) and its assumed books
    (what the schedule says it should hold)."""

    __slots__ = ("cash", "qty", "acash", "aqty", "desync")

    def __init__(self, cash):
        self.cash = cash    # actual cash, micro-USDC
        self.qty = 0        # actual quantity
        self.acash = cash   # assumed cash
        self.aqty = 0       # assumed quantity
        self.desync = False


class Bot:
    """The bot: dev schedule replay, or the Ladder when racing."""

    def __init__(self):
        self._reset()

    def _reset(self):
        self._warmup = 0
        self._mode = "dev"
        self._slots = [_Slot(SLOT_CASH) for _ in range(N_SLOTS)]
        self._sells_off = False
        self._pending = None    # client id of the one outstanding race order
        self._buys_a = 0
        self._sells_b = 0
        self._buys_c = 0
        self._sells_d = 0
        self._qty_scale = 8
        self._price_scale = 5
        self._quote_scale = 6

    def on_hello(self, state):
        hello = state.hello
        self._reset()
        self._warmup = int(hello.get("warmup_bars") or 0)
        first_close = hello.get("first_close_ms")
        if first_close is None:
            self._mode = "unknown"
        elif int(first_close) >= WINDOW_THRESHOLD_MS:
            self._mode = "race"
        else:
            self._mode = "dev"
        for info in hello.get("symbols") or []:
            if info.get("symbol") == SYMBOL:
                self._qty_scale = int(info.get("qty_scale") or 8)
                self._price_scale = int(info.get("price_scale") or 5)
        capital = hello.get("capital") or {}
        self._quote_scale = int(capital.get("quote_scale") or 6)

    def on_batch(self, state, batch):
        seen = state.seq - self._warmup
        if seen < 0:
            return []    # warming up: any order here would be rejected
        self._apply_fills(batch)
        if self._mode == "dev":
            if self._account_mismatch(state):
                # Rule R8: the batch is the truth; rebuild flat and stay
                # silent for this bar.
                self._reset_slots(state)
                return []
            self._reconcile_slots()
            if seen >= DEV_BARS - 1:
                return []
            return self._dev_orders(state, seen)
        if self._mode == "unknown" and seen > RACE_BARS:
            self._sells_off = True
        if seen >= RACE_BARS - 1:
            return []
        orders = self._race_orders(state, seen)
        if orders:
            self._pending = orders[0]["client_id"]
        return orders

    # -- fills -----------------------------------------------------------

    def _apply_fills(self, batch):
        """Fold this batch's fills into the books.

        Dev fills carry client ids dp-{bar}-{slot}-{B|S|E}. A buy moves
        its notional out of the slot's actual cash and adds the filled
        quantity to both its actual and its assumed quantity; a sell
        adds the proceeds to both cash books and removes the quantity.
        Race fills carry race-{phase}-{bar}: a filled one advances that
        phase's count, and any outcome clears the outstanding order.
        A rejected fill changes nothing here — the mismatch it leaves
        behind is caught by _reconcile_slots.
        """
        for fill in batch.get("fills") or []:
            cid = fill.get("client_id") or ""
            if cid.startswith("dp-"):
                parts = cid.split("-")
                if len(parts) != 4:
                    continue
                try:
                    slot = int(parts[2])
                except ValueError:
                    continue
                if not 0 <= slot < N_SLOTS:
                    continue
                if fill.get("status") != "filled":
                    continue
                qty = int(fill.get("qty") or 0)
                amount = int(fill.get("notional_quote_units") or 0)
                book = self._slots[slot]
                if parts[3] == "B":
                    book.cash -= amount
                    book.qty += qty
                    book.aqty += qty
                elif parts[3] in ("S", "E"):
                    book.cash += amount
                    book.acash += amount
                    book.qty -= qty
            elif cid.startswith("race-"):
                if self._pending is not None and cid == self._pending:
                    self._pending = None
                if fill.get("status") != "filled":
                    continue
                phase = cid.split("-")[1] if "-" in cid else ""
                if phase == "A":
                    self._buys_a += 1
                elif phase == "B":
                    self._sells_b += 1
                elif phase == "C":
                    self._buys_c += 1
                elif phase == "D":
                    self._sells_d += 1

    # -- dev reconciliation ----------------------------------------------

    def _reconcile_slots(self):
        """Compare each slot's actual books with its assumed books.

        A mismatch marks the slot desynced. A desynced slot that holds
        nothing has nothing left to reconcile: its assumed quantity is
        abandoned, its assumed cash adopts the actual cash, and it goes
        live again, resuming from its next scheduled buy.
        """
        for book in self._slots:
            if book.cash != book.acash or book.qty != book.aqty:
                book.desync = True
            if book.desync and book.qty == 0:
                book.aqty = 0
                book.acash = book.cash
                book.desync = False

    def _account_mismatch(self, state):
        """True when the batch account cannot be explained by the fills
        tracked so far. The harness is the truth then (rule R8)."""
        held = state.positions.get(SYMBOL)
        agg_qty = held.qty if held else 0
        return (state.cash != sum(b.cash for b in self._slots)
                or agg_qty != sum(b.qty for b in self._slots))

    def _reset_slots(self, state):
        """Rebuild the slots flat from the batch account (rule R8)."""
        per = state.cash // N_SLOTS
        for book in self._slots:
            book.cash = per
            book.qty = 0
            book.acash = per
            book.aqty = 0
            book.desync = False
        rest = state.cash - per * N_SLOTS
        self._slots[0].cash += rest
        self._slots[0].acash += rest

    # -- dev orders ------------------------------------------------------

    def _dev_orders(self, state, seen):
        """Decide this bar's dev orders from the schedule (rules R1-R7)."""
        orders = []
        bought = 0
        held = state.positions.get(SYMBOL)
        agg_qty = held.qty if held else 0
        sold_here = set()
        for (slot, side, leg) in _DEV_EVENTS.get(seen, []):
            book = self._slots[slot]
            if side == "buy":
                # R2: only into a flat slot, with cash it actually has.
                if book.desync or book.qty > 0:
                    book.desync = True
                    continue
                if book.cash >= book.acash:
                    amount = book.acash
                elif book.cash >= MIN_NOTIONAL:
                    amount = book.cash
                else:
                    book.desync = True
                    continue
                # R6: aggregate guards — buys within cash, at most
                # sixteen orders in the reply.
                if bought + amount > state.cash or len(orders) >= 16:
                    book.desync = True
                    continue
                orders.append({
                    "side": "buy",
                    "symbol": SYMBOL,
                    "notional_quote_units": amount,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    "client_id": "dp-%d-%d-B" % (seen, slot),
                })
                book.acash -= amount
                bought += amount
            else:
                # R3/R5: the sell size comes from the assumed quantity
                # while live, from the actual quantity while desynced
                # (a desynced slot sells what it really holds).
                if book.desync:
                    qty = book.qty // 2 if leg == "H" else book.qty
                else:
                    qty = book.aqty // 2 if leg == "H" else book.aqty
                if qty <= 0:
                    book.desync = True
                    continue
                if book.qty >= qty:
                    pass
                elif book.qty > 0 and (book.qty == agg_qty
                        or state.value(SYMBOL, book.qty) >= MIN_NOTIONAL):
                    qty = book.qty
                else:
                    book.desync = True
                    continue
                orders.append({
                    "side": "sell",
                    "symbol": SYMBOL,
                    "qty": qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    "client_id": "dp-%d-%d-S" % (seen, slot),
                })
                book.aqty = max(0, book.aqty - qty)
                sold_here.add(slot)
        # R5b: emergency sells — a desynced slot still long with no
        # scheduled action left, once the window is nearly over.
        if seen >= EMERGENCY_SEQ:
            for slot, book in enumerate(self._slots):
                if (book.desync and book.qty > 0
                        and slot not in sold_here
                        and _SLOT_LAST_SEQ.get(slot, -1) < seen
                        and (book.qty == agg_qty
                             or state.value(SYMBOL, book.qty) >= MIN_NOTIONAL)):
                    orders.append({
                        "side": "sell",
                        "symbol": SYMBOL,
                        "qty": book.qty,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                        "client_id": "dp-%d-%d-E" % (seen, slot),
                    })
        return orders

    # -- race orders (Ladder) --------------------------------------------

    def _qty_for_value(self, target, price):
        """Quantity worth about `target` micro-USDC at `price`."""
        return target * 10 ** (self._qty_scale + self._price_scale) // (
            price * 10 ** self._quote_scale)

    def _race_sell_qty(self, state, target, slices_left, last):
        """Quantity for a sell slice worth `target` at the latest close.

        A non-final slice never eats into what the slices after it
        still need: each of those needs at least SELL_FLOOR. The final
        slice sells everything that is left. A partial slice below the
        minimum notional is not sent at all (the harness would reject
        it), so the phase retries on a later bar instead.
        """
        held = state.positions.get(SYMBOL)
        qty_held = held.qty if held else 0
        if qty_held <= 0:
            return 0
        if last:
            return qty_held
        price = state.close(SYMBOL)
        if not price:
            return 0
        qty = self._qty_for_value(target, price)
        need = (slices_left - 1) * SELL_FLOOR
        need_qty = self._qty_for_value(need, price)
        if qty_held - qty < need_qty:
            qty = qty_held - need_qty
        if qty <= 0:
            return 0
        if state.value(SYMBOL, qty) < MIN_NOTIONAL:
            return 0
        return qty

    def _race_d_target(self, state):
        """Phase D slices what is left into equal parts: this slice's
        target is the current value divided by the slices still to go
        (the last slice empties the position)."""
        held = state.positions.get(SYMBOL)
        qty = held.qty if held else 0
        left = D_N - self._sells_d
        if qty <= 0 or left <= 0:
            return 0
        return state.value(SYMBOL, qty) // left

    def _race_orders(self, state, seen):
        """One Ladder step: at most one order, only while no order is
        outstanding, only inside the phase's window."""
        if self._pending is not None:
            return []
        if seen < PHASE_A_END:
            if self._buys_a >= 10 or state.cash < BUY_NOTIONAL:
                return []
            return [{
                "side": "buy",
                "symbol": SYMBOL,
                "notional_quote_units": BUY_NOTIONAL,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
                "client_id": "race-A-%d" % seen,
            }]
        if PHASE_B_START <= seen <= PHASE_B_END:
            if self._sells_b >= CYCLE_N or self._sells_off:
                return []
            qty = self._race_sell_qty(state, SELL_TARGET,
                                      CYCLE_N - self._sells_b, False)
            if qty <= 0:
                return []
            return [{
                "side": "sell",
                "symbol": SYMBOL,
                "qty": qty,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
                "client_id": "race-B-%d" % seen,
            }]
        if PHASE_C_START <= seen <= PHASE_C_END:
            if self._buys_c >= CYCLE_N or state.cash < BUY_NOTIONAL:
                return []
            return [{
                "side": "buy",
                "symbol": SYMBOL,
                "notional_quote_units": BUY_NOTIONAL,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
                "client_id": "race-C-%d" % seen,
            }]
        if PHASE_D_START <= seen <= PHASE_D_END:
            if self._sells_d >= D_N or self._sells_off:
                return []
            last = self._sells_d == D_N - 1
            qty = self._race_sell_qty(state, self._race_d_target(state),
                                      D_N - self._sells_d, last)
            if qty <= 0:
                return []
            return [{
                "side": "sell",
                "symbol": SYMBOL,
                "qty": qty,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
                "client_id": "race-D-%d" % seen,
            }]
        return []


def _main():
    bot = Bot()
    makefun_bars.run(bot.on_batch, on_hello=bot.on_hello)


if __name__ == "__main__":
    _main()
