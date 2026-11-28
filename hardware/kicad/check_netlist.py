#!/usr/bin/env python3
"""回路図の結線を確かめる。KiCad でネットリストを書き出し、docs/hardware.md の結線表と比べる。

使い方 (KiCad 7 以降の kicad-cli が要る):
    kicad-cli sch export netlist --format kicadsexpr -o /tmp/fsu.net FUJISOKU_SRAM_Utility.kicad_sch
    python3 check_netlist.py /tmp/fsu.net
シールド基板 (shield/FSU_Shield.kicad_sch) は --shield を付ける:
    python3 check_netlist.py --shield /tmp/shield.net
問題が無ければ OK と出る。
"""
import sys, re
TOK = re.compile(r'\s*(?:(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+))')
def parse(text):
    pos, stack = 0, [[]]
    while True:
        m = TOK.match(text, pos)
        if not m or m.end() == pos: break
        pos = m.end()
        if m.group(1): stack.append([])
        elif m.group(2): lst = stack.pop(); stack[-1].append(lst)
        elif m.group(3): stack[-1].append(m.group(3)[1:-1])
        else: stack[-1].append(m.group(4))
    return stack[0]
def find(lst, key): return [e for e in lst if isinstance(e, list) and e and e[0] == key]
SHIELD = '--shield' in sys.argv[1:]
root = parse(open([a for a in sys.argv[1:] if not a.startswith('--')][0]).read())[0]

def F(f):
    """カードの F 番号 f につながる J1 のピン。シールドは 40 ピンヘッダ (1 = F2, 2 = F1, 3 = F4 …)"""
    if not SHIELD: return ('J1', str(f))
    return ('J1', str(f - 1 if f % 2 == 0 else f + 1))
nets = {}
for n in find(find(root, 'nets')[0], 'net'):
    name = find(n, 'name')[0][1]
    nodes = {(find(nd, 'ref')[0][1], find(nd, 'pin')[0][1]) for nd in find(n, 'node')}
    nets[name] = nodes
where = {}
for name, nodes in nets.items():
    for nd in nodes: where[nd] = name
errors = []
def same(*pins, net=None, exact=False):
    ns = {where.get(p) for p in pins}
    if None in ns or len(ns) != 1: errors.append(('split', pins, [where.get(p) for p in pins])); return
    nm = ns.pop()
    if net and nm.lstrip('/') != net: errors.append(('name', net, nm))
    if exact and nets[nm] != set(pins): errors.append(('extra', nm, sorted(nets[nm] - set(pins))))
# データ・アドレス
for i in range(8): same(F(8 + i), ('U2', str(21 + i)), net='DATA%d' % i, exact=True)
for i in range(16):
    same(F(16 + i), ('U1', str(21 + i) if i < 8 else str(1 + i - 8)), net='ADDR%d' % i, exact=True)
# A16-A19 = カードの F32-F35 = ch7 (U2) GPB4-GPB7 (ピン 5-8)。v3.0
for i in range(4): same(F(32 + i), ('U2', str(5 + i)), net='ADDR%d' % (16 + i), exact=True)
# 制御線 (ch7 GPB0-GPB3)
same(F(5), ('U2', '1'), net='CE2', exact=True)    # GPB0 CE2
same(F(7), ('U2', '2'), exact=True)               # GPB1 /OE
same(F(4), ('U2', '3'), exact=True)               # GPB2 /CE1
same(F(6), ('U2', '4'), exact=True)               # GPB3 /WE
same(F(37), ('A1', '17'), exact=True)             # /CARD DET - D2
same(F(2), ('A1', '11'), ('R1', '1'), net='BATT_DET', exact=True)
# SPI と I2C
# SPI。SD カード (J2) は U4 (秋月 129507、TI TXS0104E) の 3.3 V 側 (A) につなぐ: Bn (5 V) ⇔ An (3.3 V)
# U4 のピン: 1 VA, 2 A1, 3 A2, 4 A3, 5 A4, 6 OE, 7 GND, 8 B4, 9 B3, 10 B2, 11 B1, 12 VB
same(('A1', '28'), ('U1', '12'), ('U2', '12'), ('U3', '6'), ('U4', '9'), ('J5', '5'), net='SCK', exact=True)    # B3
same(('A1', '26'), ('U1', '13'), ('U2', '13'), ('U3', '5'), ('U4', '10'), ('J5', '4'), net='MOSI', exact=True)  # B2
same(('A1', '27'), ('U1', '14'), ('U2', '14'), ('U3', '2'), ('U4', '11'), ('J5', '3'), net='MISO', exact=True)  # B1
same(('U4', '2'), ('J2', '2'), net='SD_MISO', exact=True)   # A1
same(('U4', '3'), ('J2', '3'), net='SD_MOSI', exact=True)   # A2
same(('U4', '4'), ('J2', '4'), net='SD_SCK', exact=True)    # A3
same(('U4', '5'), ('J2', '5'), exact=True)                  # A4 /CS (SD) = Arduino D7 (B4)
same(('A1', '23'), ('U4', '6'), net='SD_OE', exact=True)    # D8 → OE (High で動く)
same(('A1', '19'), ('U1', '11'), ('U2', '11'), exact=True)   # D4 /CS MCP
same(('A1', '20'), ('U1', '18'), ('U2', '18'), exact=True)   # D5 /RESET
same(('A1', '21'), ('U3', '1'), exact=True)                  # D6 /CS SRAM
same(('A1', '22'), ('U4', '8'), ('J5', '6'), exact=True)     # D7 /CS SD (B4) と J5 の CS (5 V)
same(('A1', '25'), ('J5', '7'), net='SPI_CS2', exact=True)   # D10 = J5 の CS2
same(('A1', '13'), ('J4', '2'), net='SDA', exact=True)   # Grove (5 V、LCD もここ)
same(('A1', '14'), ('J4', '1'), net='SCL', exact=True)
# 電源
p5 = [('A1','5'),('U1','9'),('U1','16'),('U1','17'),('U2','9'),('U2','15'),('U2','16'),('U2','17'),('U3','8'),('U3','7'),
      F(3),F(36),('J2','7'),('J5','2'),('J4','3'),('U4','12'),('U5','2'),('C1','1'),('C2','1'),('C3','1'),('C4','1')]
p33 = [('U5','5'),('U4','1'),('J2','1')]   # 3.3 V (U5 DROK 降圧コンバーターの OUT+) → U4 の LV と SD カード
gnd = [('A1','6'),('A1','7'),('A1','29'),('U1','10'),('U1','15'),('U2','10'),('U3','4'),F(1),F(38),
       ('J2','6'),('J5','1'),('J4','4'),('U4','7'),('U5','3'),('U5','4'),('R1','2'),
       ('C1','2'),('C2','2'),('C3','2'),('C4','2')]
same(*p5, net='+5V')
same(*p33, net='+3V3')
same(*gnd, net='GND')
for name, lst in (('+5V', p5), ('+3V3', p33), ('GND', gnd)):
    extra = {p for p in nets[where[lst[0]]] if p not in lst and not p[0].startswith('#')}
    if extra: errors.append(('extra ' + name, sorted(extra)))
# 未接続のはずのピン (MCP の INT など) が他とつながっていないこと
nc = [('U1','19'),('U1','20'),('U2','19'),('U2','20'),('A1','18'),('U3','3'),('A1','4'),('U5','1')]   # U5 1 = EN (使わない)   # A1 4 = 3V3 ピン (使わない)
if SHIELD: nc += [('J1','39'),('J1','40')]   # ヘッダの 39/40 は空き
for p in nc:
    if p in where and len(nets[where[p]]) > 1: errors.append(('should be unconnected', p, nets[where[p]]))
print('nets:', len(nets))
print('OK' if not errors else '\n'.join(map(str, errors)))
sys.exit(1 if errors else 0)
