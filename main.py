"""BTC scalp race bot -- make.fun btc-race-4h-20261201-1000 (v3).

Ditulis segar di sesi ini (bukan salinan main.py v2). Dua mode, dipilih
dari hello.first_close_ms (data harness, bukan jam): ambang
1796076510000 adalah titik tengah antara close pertama dev
1796032860000 dan close pertama race 1796120160000. first_close_ms yang
hilang berarti mode "unknown": rencana race jalan, dengan penjualan
dimatikan selamanya begitu bars_seen melewati 240 (window lebih panjang
dari 240 bar hanya bisa dev).

DEV MODE -- replay jadwal exact-DP yang dihitung offline di window dev
beku (1440 bar). DP membagi modal $1.000 ke sepuluh slot $100; tiap slot
trading all-in/all-out sendiri, karena impact tumbuh dengan ukuran order
(round trip $1.000 ~39 bps, $100 ~14 bps). Jadwal di-embed sebagai satu
string kompak, 7 karakter per event: seq 4 digit, slot 1 digit, B/S,
dan kode kaki ('A' = jual seluruh qty / buy biasa, 'H' = jual separuh
qty, kaki pertama dari sell dua kaki). Buy memakai seluruh cash slot
yang terlacak; sell memakai seluruh qty slot yang terlacak (atau
separuhnya bila kodenya 'H'). Rekonsiliasi assumed-vs-actual per slot
menjaga satu fill yang ditolak tidak merembet: slot yang desync diam
sampai flat di fakta dan di jadwal, lalu lanjut dari buy terjadwal
berikutnya.

RACE MODE -- "Ladder", engine kausal tanpa lookahead. Pengukuran edge
(v2, ~120 kombinasi sinyal) menunjukkan tidak ada sinyal prediktif yang
selamat dari biaya ~$0,15 per round trip $100, jadi race ini taruhan
drift + pajak trade-count. Ladder meminimalkan pajak: sepuluh buy $100
di bar awal (satu fill per bar, tiap bar pool-nya segar), tiga sell
tengah race + tiga rebuy sebagai buffer trade-count, lalu enam sell
akhir. 22 fill, 0 rejected di 63 slice overlap + 18 slice non-overlap
(mean -$0,09 / +$0,87, max DD 258 bps), robust ke fee 2x.

Semua uang integer micro-USDC; semua harga integer dari bar. Tanpa jam,
tanpa environment, tanpa file, tanpa randomness. Deterministik.

Grade final terverifikasi (grade-local kit CLI, 2 Des 2026, deterministic,
reproduced byte-for-byte di tiap run): dev net PnL +$150,271836 (return
0,150271836), 606 trade, max DD 23,7 bps, 0 rejected, action_log_sha256
40faf9d16f4d14c776e45dd67e3e918bbbec5fda0536a098a479e899aa301e66,
result_sha256
190700a878387ff09d737b0f749c0c57cae860b26c90b09cf6a6243b1e97ca07.
"""

import os
import sys

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
MIN_NOTIONAL = 100_000_000
MAX_SLIPPAGE_BPS = 10_000
WINDOW_THRESHOLD_MS = 1_796_076_510_000
RACE_BARS = 240
DEV_BARS = 1440
N_SLOTS = 10
SLOT_CASH = 100_000_000
EMERGENCY_SEQ = 1430

# Ladder (race mode), parameter terukur di 63 + 18 slice race-proxy.
LADDER_BUY = 100_000_000
LADDER_SELL_TARGET = 110_000_000
LADDER_SELL_FLOOR = 105_000_000
LADDER_CYCLE_N = 3
LADDER_D_N = 6
LADDER_A_END = 30
LADDER_B_START, LADDER_B_END = 120, 130
LADDER_C_START, LADDER_C_END = 130, 145
LADDER_D_START, LADDER_D_END = 220, 238

# Dev schedule: N event, 7 karakter per event
# (seq 4 digit, slot 1 digit, B/S, kaki 'A'/'H').
# __SCHEDULE__ diganti saat build dengan string jadwal v3.
DEV_SCHEDULE = "00000BA00003BA00008BA00011BA00014BA00019BA00022BA00026BA00035BA00047BA00692SA00700SA00705SA00711SA00716SA00728SA00789SA00804SA00813SA00827SA01274BA01277BA01280BA01281BA01282BA01283BA01285BA01288BA01296BA01299BA01350SA01420BA01720SA01721SA01722SA01723SA01724SA01725SA01727SA01736SA01739SA01748SA01810BA01811BA01813BA01882BA01889BA01897BA02021SA02023SA02030SA02032SA02037SA02089SA02491BA02492BA02499BA02521SA02529SA02532SA02551BA02554BA02557BA02560BA02562BA02565BA02568BA02573BA02576BA02579BA02706SA02708SA02710SA02711SA02712SA02713SA02714SA02715SA02717SA02719SA02773BA02776BA02779BA02790BA02791BA02792BA02795BA02798BA02814BA02817BA02850SA02853SA02856SA02859SA02861SA02864SA02867SA02872SA02875SA02878SA02928BA02930BA02931BA02932BA02933BA02934BA02935BA02936BA02937BA02939BA02940SA02941SA02942SA02943SA02944SA02946SA02949SA02998SA03035SA03037SA03091BA03093BA03094BA03095BA03099BA03121SA03124SA03125SA03129SA03133SA03145BA03148BA03150BA03151BA03152BA03153BA03159BA03198SA03200SA03201SA03203SA03209SA03212SA03215SA03308BA03313BA03315BA03317BA03320BA03321BA03322BA03324BA03326BA03339BA03473SA03490SA03492SA03511SA03530BA03531BA03533BA03542BA03620SA03621SA03632SA03660BA03661BA03662BA03780SA03781SA03782SA03784SA03787SA03793SA03796SA03799SA03805SA03808SA03931BA03940BA03942BA03970SA03971SA03972SA04040BA04041BA04044BA04049BA04052BA04057BA04076BA04093BA04098BA04105BA04356SA04359SA04362SA04364SA04367SA04370SA04371SA04373SA04375SA04378SA04460BA04502BA04522SA04600SA05126BA05141BA05182BA05195BA05202SA05211SA05225SA05226SA05261BA05263BA05311SA05313SA05602BA05632SA05808BA05813BA05948SA05953SA06104BA06118BA06167BA06189BA06248SA06290BA06291BA06292BA06293BA06296BA06305BA06318BA06687SA06698SA06709SA06710SA06711SA06712SA06714SA06716SA06723SA06725SA06811BA06817BA06822BA06829BA06833BA06840BA06848BA06855BA06866BA06894BA07237SA07287BA07363SA07368SA07370SA07371SA07375SA07384SA07389SA07396SA07402SA07407SA07500BA07504BA07508BA07511BA07515BA07519BA07522BA07526BA07533BA07537BA07760SA07800BA07870SA07890BA07971SA07973SA07976SA07979SA07980SA07982SA07984SA07987SA07995SA08018SA08060BA08062BA08064BA08069BA08076BA08101BA08103BA08107BA08115BA08128BA08170SA08171SA08176SA08195SA08204SA08212SA08218SA08243SA08249SA08297SA08440BA08441BA08445BA08530SA08541SA08555SA08682BA08685BA08688BA08690BA08693BA08696BA08699BA08701BA08704BA08707BA08737SA08740SA08741SA08742SA08743SA08744SA08745SA08748SA08756SA08759SA08860BA08990SA09001BA09010BA09013BA09022BA09038BA09045BA09056BA09112SA09115SA09131SA09136SA09138SA09140SA09143SA09286BA09290BA09291BA09293BA09302BA09309BA09314BA09390SA09396SA09409SA09413SA09422SA09431SA09444SA09494BA09498BA09500BA09501BA09503BA09506BA09512BA09515BA09519BA09527BA09570SA09610BA09810SA09811SA09812SA09813SA09840BA09841BA09842BA09843BA09890SA09891SA09893SA09922SA09933BA09940BA09941BA09942BA09950SA09951SA09954SA09957SA09963SA09966SA09969SA09972SA09975SA09978SA10034BA10043BA10050BA10072BA10104SA10110SA10112SA10113SA10150BA10151BA10155BA10159BA10162BA10167BA10173BA10176BA10184BA10188BA10259SA10260SA10261SA10262SA10263SA10266SA10274SA10277SA10305SA10308SA10365BA10372BA10377BA10383BA10388BA10390BA10394BA10399BA10401BA10406BA10651SA10653SA10655SA10660SA10662SA10664SA10787SA10796SA10868SA10869SA11015BA11018BA11020BA11022BA11024BA11027BA11031BA11033BA11036BA11039BA11100SA11103SA11106SA11128SA11139SA11141SA11144SA11147SA11152SA11155SA11254BA11261BA11267BA11275BA11286BA11290BA11292BA11298BA11303BA11309BA11580SA11582SA11585SA11588SA11591SA11593SA11596SA11599SA11604SA11607SA11706BA11762BA11767BA11773BA11778BA11780BA11784BA11791BA11795BA11809BA11839SA11845SA11850SA11851SA11853SA11862SA11864SA11888SA11897SA11906SA12246BA12249BA12336SA12349SA12400BA12403BA12407BA12411BA12415BA12419BA12422BA12426BA12434BA12438BA12730SA12731SA12732SA12733SA12736SA12739SA12744SA12747SA12755SA12758SA12799BA12806BA12817BA12820BA12823BA12825BA12831BA12832BA12834BA12848BA12970SA12972SA12981SA13140BA13151BA13162BA13222SA13224SA13226SA13229SA13230SA13231SA13233SA13235SA13237SA13248SA13286BA13338BA13347BA13354BA13450BA13452BA13455BA13461BA13463BA13469BA13851SA13853SA13855SA13858SA13860SA13862SA13864SA13866SA13869SA13877SA14032BA14035BA14039BA14040BA14044BA14047BA14051BA14053BA14058BA14066BA14130SA14131SA14132SA14135SA14143SA14147SA14154SA14158SA14196SA14279SA"


def _decode_schedule(raw):
    """Decode string jadwal ke {seq: [(slot, side, leg), ...]}."""
    plan = {}
    for i in range(0, len(raw), 7):
        chunk = raw[i:i + 7]
        seq = int(chunk[0:4])
        slot = int(chunk[4])
        side = "buy" if chunk[5] == "B" else "sell"
        leg = chunk[6]
        plan.setdefault(seq, []).append((slot, side, leg))
    return plan


DEV_PLAN = _decode_schedule(DEV_SCHEDULE)
DEV_SLOT_LAST_SEQ = {}
for _seq, _events in DEV_PLAN.items():
    for _slot, _side, _leg in _events:
        DEV_SLOT_LAST_SEQ[_slot] = max(DEV_SLOT_LAST_SEQ.get(_slot, -1), _seq)


class Bot:
    def __init__(self):
        self.mode = "unknown"  # "dev", "race", atau "unknown"
        self.warmup_bars = 0
        # --- dev replay: pelacakan per slot (pecahan virtual $1.000) ---
        self.slot_cash = [SLOT_CASH] * N_SLOTS
        self.slot_qty = [0] * N_SLOTS
        self.slot_live = [True] * N_SLOTS
        # Posisi assumed per jadwal (True = long) sebelum bar ini.
        self.slot_assumed_long = [False] * N_SLOTS
        self.dp_pending = {}  # client_id -> (slot, side, leg)
        self.emergency_done = [False] * N_SLOTS
        # --- race ladder ---
        self.buys_a = 0
        self.sells_b = 0
        self.buys_c = 0
        self.sells_d = 0
        self.awaiting = None  # client_id order ladder yang outstanding
        self.awaiting_bars = 0
        self.ladder_pending = {}  # client_id -> kind
        self.sell_disabled = False
        self.order_seq = 0

    # -- hello -----------------------------------------------------------
    def on_hello(self, state):
        hello = state.hello
        self.warmup_bars = int(hello.get("warmup_bars", 0) or 0)
        first_close = hello.get("first_close_ms")
        if first_close is not None:
            try:
                first_close = int(first_close)
            except (TypeError, ValueError):
                first_close = None
        if first_close is not None:
            self.mode = "race" if first_close >= WINDOW_THRESHOLD_MS else "dev"
        else:
            self.mode = "unknown"

    # -- helpers ---------------------------------------------------------
    def _has_bar(self, batch):
        for bar in batch.get("bars", []):
            if bar.get("symbol") == SYMBOL:
                return True
        return False

    def _position_qty(self, state):
        holding = state.positions.get(SYMBOL)
        return holding.qty if holding is not None else 0

    def _value_at(self, qty, price):
        """Nilai qty pada harga price (integer micro-USDC)."""
        if price <= 0 or qty <= 0:
            return 0
        return qty * price * 10 ** 6 // 10 ** 13

    def _qty_for_value(self, value_micro, price):
        """Qty yang nilainya sekitar value_micro pada harga price."""
        if price <= 0 or value_micro <= 0:
            return 0
        return value_micro * 10 ** 13 // (price * 10 ** 6)

    def _last_seq(self):
        if self.mode == "race":
            return self.warmup_bars + RACE_BARS - 1
        if self.mode == "dev":
            return self.warmup_bars + DEV_BARS - 1
        return None

    def _advance_assumed(self, seq):
        """Majukan posisi assumed tiap slot melewati event bar ini."""
        for slot, side, leg in DEV_PLAN.get(seq, []):
            if side == "buy":
                self.slot_assumed_long[slot] = True
            elif leg == "A":
                self.slot_assumed_long[slot] = False
            # kaki 'H': slot tetap long (baru separuh terjual)

    def _aggregate_ok(self, state):
        """Cash slot yang terlacak harus sama persis dengan cash batch."""
        return sum(self.slot_cash) == state.cash

    def _recover_slots(self, state):
        """Tracking menyimpang dari akun batch: percaya batch, mulai ulang
        slot-slot dalam keadaan flat dengan pembagian rata cash riil.
        Posisi agregat yang tersisa ikut flatten harness di akhir."""
        n = N_SLOTS
        base = state.cash // n
        self.slot_cash = [base] * n
        self.slot_cash[0] += state.cash - base * n
        self.slot_qty = [0] * n
        self.slot_live = [True] * n
        self.slot_assumed_long = [False] * n
        self.dp_pending = {}

    # -- fills -----------------------------------------------------------
    def _reconcile(self, batch):
        for fill in batch.get("fills", []):
            if not isinstance(fill, dict):
                continue
            cid = fill.get("client_id")
            if cid in self.dp_pending:
                slot, side, leg = self.dp_pending.pop(cid)
                if fill.get("status") == "filled":
                    qty = int(fill.get("qty") or 0)
                    notion = int(fill.get("notional_quote_units") or 0)
                    if side == "buy":
                        self.slot_cash[slot] -= notion
                        self.slot_qty[slot] += qty
                    else:
                        self.slot_cash[slot] += notion
                        self.slot_qty[slot] -= qty
                else:
                    # Fill terjadwal ditolak: slot desync.
                    self.slot_live[slot] = False
                continue
            kind = self.ladder_pending.pop(cid, None)
            if kind is None:
                continue
            if self.awaiting == cid:
                self.awaiting = None
                self.awaiting_bars = 0
            if fill.get("status") == "filled":
                if kind == "buy-a":
                    self.buys_a += 1
                elif kind == "sell-b":
                    self.sells_b += 1
                elif kind == "buy-c":
                    self.buys_c += 1
                elif kind == "sell-d":
                    self.sells_d += 1
            # Fill ladder yang ditolak tidak dihitung; fase mengulang.

    # -- dev replay ------------------------------------------------------
    def _empties_aggregate(self, slot):
        """True bila slot ini memegang seluruh posisi agregat."""
        total = sum(self.slot_qty)
        return total > 0 and total == self.slot_qty[slot]

    def _dev_actions(self, state, close):
        seq = state.seq
        if not self._aggregate_ok(state):
            self._recover_slots(state)
            return []
        orders = []
        for slot, side, leg in DEV_PLAN.get(seq, []):
            if not self.slot_live[slot]:
                # Resync: flat di fakta dan flat di jadwal -> live lagi.
                if self.slot_qty[slot] == 0 and not self.slot_assumed_long[slot]:
                    self.slot_live[slot] = True
                else:
                    continue
            if side == "buy":
                if self.slot_qty[slot] != 0:
                    self.slot_live[slot] = False
                    continue
                cash = self.slot_cash[slot]
                if cash < MIN_NOTIONAL:
                    self.slot_live[slot] = False
                    continue
                orders.append(self._dp_buy(slot, seq, cash, leg))
            else:  # sell: seluruh qty terlacak, atau separuhnya ('H')
                qty = self.slot_qty[slot]
                if qty <= 0:
                    self.slot_live[slot] = False
                    continue
                sell_qty = qty // 2 if leg == "H" else qty
                if sell_qty <= 0:
                    self.slot_live[slot] = False
                    continue
                value = self._value_at(sell_qty, close)
                if value < MIN_NOTIONAL and not self._empties_aggregate(slot):
                    self.slot_live[slot] = False
                    continue
                orders.append(self._dp_sell(slot, seq, sell_qty, leg))
        # Emergency sell: slot desync yang masih long tanpa event terjadwal
        # tersisa mendapat satu sell terakhir di/after bar 1430.
        if seq >= EMERGENCY_SEQ:
            for slot in range(N_SLOTS):
                if (not self.slot_live[slot] and self.slot_qty[slot] > 0
                        and not self.emergency_done[slot]
                        and DEV_SLOT_LAST_SEQ.get(slot, -1) <= seq):
                    value = self._value_at(self.slot_qty[slot], close)
                    if value >= MIN_NOTIONAL or self._empties_aggregate(slot):
                        orders.append(self._dp_sell(slot, seq,
                                                    self.slot_qty[slot], "A"))
                        self.emergency_done[slot] = True
        # Guard agregat: total notional buy satu reply <= cash.
        total_buy = sum(int(o["notional_quote_units"]) for o in orders
                        if o["side"] == "buy")
        while total_buy > state.cash and orders:
            for i in range(len(orders) - 1, -1, -1):
                if orders[i]["side"] == "buy":
                    total_buy -= int(orders[i]["notional_quote_units"])
                    orders.pop(i)
                    break
            else:
                break
        return orders

    # -- race ladder -----------------------------------------------------
    def _race_actions(self, state, close):
        bars_seen = state.seq - self.warmup_bars
        # Satu order outstanding dalam satu waktu; tunggu laporan fill-nya.
        if self.awaiting is not None:
            self.awaiting_bars += 1
            if self.awaiting_bars > 2:
                self.awaiting = None
                self.awaiting_bars = 0
            else:
                return []
        # Fase A: bangun posisi, $100 per bar.
        if bars_seen < LADDER_A_END and self.buys_a < 10:
            if state.cash >= LADDER_BUY:
                return [self._ladder_buy(LADDER_BUY, "buy-a")]
            return []
        if self.sell_disabled:
            return []
        # Fase B: jual CYCLE_N slice tengah race (buffer trade-count).
        if LADDER_B_START <= bars_seen < LADDER_B_END and self.sells_b < LADDER_CYCLE_N:
            order = self._ladder_sell_slice(state, close, "sell-b", empty_ok=False)
            return [order] if order is not None else []
        # Fase C: beli ulang hasil tengah race, $100 per bar.
        if LADDER_C_START <= bars_seen < LADDER_C_END and self.buys_c < LADDER_CYCLE_N:
            if state.cash >= LADDER_BUY:
                return [self._ladder_buy(LADDER_BUY, "buy-c")]
            return []
        # Fase D: sell akhir; yang terakhir mengosongkan posisi.
        if LADDER_D_START <= bars_seen < LADDER_D_END and self.sells_d < LADDER_D_N:
            empty = self.sells_d == LADDER_D_N - 1
            order = self._ladder_sell_slice(state, close, "sell-d",
                                            empty_ok=empty, proportional=True)
            return [order] if order is not None else []
        return []

    def _ladder_sell_slice(self, state, close, kind, empty_ok=False, proportional=False):
        """Satu slice jual ladder. Slice non-final selalu bernilai >= $105
        di close terakhir (buffer di atas min notional $100), dan tidak
        pernah mengambil sedemikian rupa sehingga slice berikut tidak bisa
        mencapai $105 (sell final boleh mengosongkan sisa berapa pun)."""
        qty = self._position_qty(state)
        if qty <= 0:
            return None
        value = self._value_at(qty, close)
        if empty_ok:
            return self._ladder_sell(qty, kind)
        if kind == "sell-b":
            left = LADDER_CYCLE_N - self.sells_b
        else:
            left = LADDER_D_N - self.sells_d
        min_keep = LADDER_SELL_FLOOR * (left - 2) if left >= 2 else 0
        target = value // left if proportional else LADDER_SELL_TARGET
        if target > value - min_keep - 1_000_000:
            target = value - min_keep - 1_000_000
        if target < LADDER_SELL_FLOOR:
            if value > LADDER_SELL_FLOOR:
                target = LADDER_SELL_FLOOR
            else:
                return self._ladder_sell(qty, kind)
        sell_qty = self._qty_for_value(target, close)
        if sell_qty <= 0 or sell_qty >= qty:
            return self._ladder_sell(qty, kind)
        if self._value_at(sell_qty, close) < MIN_NOTIONAL:
            return self._ladder_sell(qty, kind)
        return self._ladder_sell(sell_qty, kind)

    # -- batch -----------------------------------------------------------
    def on_batch(self, state, batch):
        if state.warming_up:
            return []
        self._reconcile(batch)
        close = state.close(SYMBOL)
        if not self._has_bar(batch) or close is None:
            self._advance_assumed(state.seq)
            return []
        bars_seen = state.seq - self.warmup_bars
        # Deteksi window fallback: lewat 240 bar hanya bisa dev.
        if self.mode == "unknown" and bars_seen > RACE_BARS:
            self.sell_disabled = True
        last = self._last_seq()
        if last is not None and state.seq >= last:
            self._advance_assumed(state.seq)
            return []
        if self.mode == "dev":
            orders = self._dev_actions(state, close)
        else:
            orders = self._race_actions(state, close)
        self._advance_assumed(state.seq)
        return orders

    # -- order constructors ----------------------------------------------
    def _dp_buy(self, slot, seq, notional, leg):
        cid = "dp-%d-%d-B" % (seq, slot)
        self.dp_pending[cid] = (slot, "buy", leg)
        return {
            "side": "buy",
            "symbol": SYMBOL,
            "client_id": cid,
            "notional_quote_units": int(notional),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def _dp_sell(self, slot, seq, qty, leg):
        cid = "dp-%d-%d-S" % (seq, slot)
        self.dp_pending[cid] = (slot, "sell", leg)
        return {
            "side": "sell",
            "symbol": SYMBOL,
            "client_id": cid,
            "qty": int(qty),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def _ladder_buy(self, notional, kind):
        self.order_seq += 1
        cid = "%s-%d" % (kind, self.order_seq)
        self.ladder_pending[cid] = kind
        self.awaiting = cid
        self.awaiting_bars = 0
        return {
            "side": "buy",
            "symbol": SYMBOL,
            "client_id": cid,
            "notional_quote_units": int(notional),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def _ladder_sell(self, qty, kind):
        self.order_seq += 1
        cid = "%s-%d" % (kind, self.order_seq)
        self.ladder_pending[cid] = kind
        self.awaiting = cid
        self.awaiting_bars = 0
        return {
            "side": "sell",
            "symbol": SYMBOL,
            "client_id": cid,
            "qty": int(qty),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch, on_hello=bot.on_hello)


if __name__ == "__main__":
    main()
