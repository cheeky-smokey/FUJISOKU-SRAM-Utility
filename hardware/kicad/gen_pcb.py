#!/usr/bin/env python3
"""FUJISOKU SRAM Utility の Arduino UNO R4 シールド基板 (KiCad 7) を作る。

shield/FSU_Shield.kicad_sch (gen_schematic.py --shield が作る) のネットリストから基板を組み立て、
部品を置き、Freerouting で自動配線し、GND のベタを敷いて、DRC とガーバーの書き出しまで行う。

    python3 gen_schematic.py --shield
    python3 gen_pcb.py

要るもの: KiCad 7 (kicad-cli と pcbnew の Python モジュール)、KiCad の標準フットプリント
(既定 /usr/share/kicad/footprints、環境変数 KICAD7_FOOTPRINT_DIR で変更可)、
Java と Freerouting 1.9 (環境変数 FREEROUTING_JAR、既定 ~/tools/freerouting.jar)。
画面の無い環境では xvfb-run を使う。

できるもの (shield/):
    FSU_Shield.kicad_pcb / .kicad_pro / fp-lib-table / FSU.pretty/   KiCad のプロジェクト
    gerber/FSU_Shield_gerber.zip    基板メーカーに出すガーバーとドリル
    FSU_Shield_top.png, FSU_Shield_bottom.png   確認用の画像
    drc_report.txt                  DRC の結果

座標は Arduino の基板の左下を原点、右が +x、上が +y (mm)。Arduino の公式図面と同じ向き。
"""
import os, re, sys, json, math, shutil, subprocess, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
SH = os.path.join(HERE, 'shield')
NAME = 'FSU_Shield'
FPDIR = os.environ.get('KICAD7_FOOTPRINT_DIR', '/usr/share/kicad/footprints')
FREEROUTING = os.environ.get('FREEROUTING_JAR', os.path.expanduser('~/tools/freerouting.jar'))
PCB = os.path.join(SH, NAME + '.kicad_pcb')
PRO = os.path.join(SH, NAME + '.kicad_pro')
SCH = os.path.join(SH, NAME + '.kicad_sch')
NS = uuid.UUID('9d4c2b7e-5a61-4f3e-8b2d-1c0a9e8f7d6c')

# 設計ルール (JLCPCB などの標準 2 層、1.6 mm、1 oz で余裕のある値)
TRACK, POWER_TRACK, CLEAR = 0.3, 0.6, 0.25           # mm
VIA, VIA_DRILL = 0.8, 0.4

# ---------------------------------------------------------------------------------------------
# S 式 (gen_schematic.py と同じ)
# ---------------------------------------------------------------------------------------------
TOK = re.compile(r'\s*(?:(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+))')
class Atom(str): pass
A = Atom
def parse(text):
    pos, stack = 0, [[]]
    while True:
        m = TOK.match(text, pos)
        if not m or m.end() == pos: break
        pos = m.end()
        if m.group(1): stack.append([])
        elif m.group(2): lst = stack.pop(); stack[-1].append(lst)
        elif m.group(3): stack[-1].append(m.group(3)[1:-1].replace('\\"', '"').replace('\\\\', '\\'))
        else: stack[-1].append(Atom(m.group(4)))
    return stack[0]
def num(v):
    s = ('%.4f' % v).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s
def dump(x, ind=0):
    if isinstance(x, list):
        if all(not isinstance(e, list) for e in x): return '(' + ' '.join(dump(e) for e in x) + ')'
        out = '(' + dump(x[0])
        for e in x[1:]:
            out += ('\n' + '  ' * (ind + 1) + dump(e, ind + 1)) if isinstance(e, list) else (' ' + dump(e))
        return out + ')'
    if isinstance(x, Atom): return str(x)
    if isinstance(x, (int, float)): return num(x)
    return '"' + x.replace('\\', '\\\\').replace('"', '\\"') + '"'
def find(lst, key): return [e for e in lst if isinstance(e, list) and e and e[0] == key]
_n = [0]
def uid(tag=''):
    _n[0] += 1
    return str(uuid.uuid5(NS, '%s/%d' % (tag, _n[0])))

# ---------------------------------------------------------------------------------------------
# 1. シールド用の Arduino のフットプリント (FSU.pretty/Arduino_UNO_R4_Shield)
# ---------------------------------------------------------------------------------------------
# KiCad 標準の Module:Arduino_UNO_R3 は、上から見るとデジタル側のピンが下に来る (Arduino を裏返して
# 載せる向き)。シールドは Arduino と同じ向きで上に重ねるので、上下を反転したものを作る。
# 原点は Arduino の基板の左下の角。パッド番号は標準のまま (シンボル MCU_Module:Arduino_UNO_R3 と一致)。
UNO_HOLES = [(13.97, 2.54), (15.24, 50.8), (66.04, 7.62), (66.04, 35.56)]
UNO_OUTLINE = [(0, 0), (66.04, 0), (66.04, 2.54), (68.58, 5.08), (68.58, 37.85), (66.04, 40.39),
               (66.04, 51.82), (64.52, 53.34), (0, 53.34)]     # Arduino UNO の外形 (参考)
# シールドの外形: UNO (幅 68.58) の右に 17.78 mm 広げ、Grove・SD 用のレベル変換・SD のヘッダ・3.3 V を置く
BOARD_W, BOARD_H = 86.36, 53.34
OUTLINE = [(0, 0), (BOARD_W, 0), (BOARD_W, BOARD_H), (0, BOARD_H)]
FP_ARDUINO = 'Arduino_UNO_R4_Shield'

def make_arduino_footprint():
    src = parse(open(os.path.join(FPDIR, 'Module.pretty', 'Arduino_UNO_R3_WithMountingHoles.kicad_mod'), encoding='utf-8').read())[0]
    def tr(node):   # 標準のフットプリントの座標 (fx, fy) → シールドの座標 (x, -y)
        if not isinstance(node, list): return node
        if node and node[0] in ('at', 'start', 'end', 'xy', 'mid', 'center') and len(node) >= 3:
            out = [node[0], float(node[1]) + 27.94, -(float(node[2]) + 2.54)] + node[3:]
            if node[0] == 'at' and len(out) > 3 and not str(out[3]).startswith('unlocked'): out[3] = 0
            return out
        return [tr(e) for e in node]
    def layer_of(e):
        ls = find(e, 'layer')
        return ls[0][1] if ls else None
    out = [A('footprint'), FP_ARDUINO, [A('version'), A('20221018')], [A('generator'), A('pcbnew')], [A('layer'), 'F.Cu'],
           [A('descr'), 'Arduino UNO R3 / R4 (Minima, WiFi) shield, seen from the top. Vertically mirrored copy of '
                        'Module:Arduino_UNO_R3_WithMountingHoles (that one is drawn for an Arduino mounted upside down). '
                        'Origin = lower left corner of the Arduino board.'],
           [A('tags'), 'Arduino UNO R3 R4 shield'], [A('attr'), A('through_hole')]]
    stroke = lambda w: [A('stroke'), [A('width'), w], [A('type'), A('solid')]]
    out.append([A('fp_text'), A('reference'), 'REF**', [A('at'), 2, -51.5], [A('layer'), 'F.Fab'],
                [A('effects'), [A('font'), [A('size'), 1, 1], [A('thickness'), 0.15]]], [A('tstamp'), uid('fp')]])
    out.append([A('fp_text'), A('value'), FP_ARDUINO, [A('at'), 34, -27], [A('layer'), 'F.Fab'],
                [A('effects'), [A('font'), [A('size'), 1, 1], [A('thickness'), 0.15]]], [A('tstamp'), uid('fp')]])
    for e in src:
        if not isinstance(e, list): continue
        if e[0] == 'fp_line' and layer_of(e) == 'F.Fab':     # Arduino の外形と USB / DC ジャックの位置
            out.append(tr([A('fp_line'), find(e, 'start')[0], find(e, 'end')[0], stroke(0.1), [A('layer'), 'F.Fab'], [A('tstamp'), uid('fp')]]))
        elif e[0] == 'pad':
            p = tr([x for x in e if not (isinstance(x, list) and x and x[0] == 'tstamp')])
            p.append([A('tstamp'), uid('fp')])
            out.append(p)
    # ヘッダの列と取り付け穴の周りだけをコートヤード (部品どうしの重なりの確認範囲) にする
    for (x0, x1, y) in [(26.67, 64.77, 2.54), (17.53, 64.77, 50.8)]:
        out.append([A('fp_rect'), [A('start'), x0, -(y + 1.27)], [A('end'), x1, -(y - 1.27)], stroke(0.05), [A('fill'), A('none')], [A('layer'), 'F.CrtYd'], [A('tstamp'), uid('fp')]])
        out.append([A('fp_rect'), [A('start'), x0 + 0.1, -(y + 1.17)], [A('end'), x1 - 0.1, -(y - 1.17)], stroke(0.12), [A('fill'), A('none')], [A('layer'), 'F.SilkS'], [A('tstamp'), uid('fp')]])
    for (hx, hy) in UNO_HOLES:   # M3 のねじ頭の分
        out.append([A('fp_circle'), [A('center'), hx, -hy], [A('end'), hx + 3.0, -hy], stroke(0.05), [A('fill'), A('none')], [A('layer'), 'F.CrtYd'], [A('tstamp'), uid('fp')]])
    os.makedirs(os.path.join(SH, 'FSU.pretty'), exist_ok=True)
    with open(os.path.join(SH, 'FSU.pretty', FP_ARDUINO + '.kicad_mod'), 'w', encoding='utf-8') as f:
        f.write(dump(out) + '\n')
    with open(os.path.join(SH, 'fp-lib-table'), 'w', encoding='utf-8') as f:
        f.write('(fp_lib_table\n  (version 7)\n  (lib (name "FSU")(type "KiCad")(uri "${KIPRJMOD}/FSU.pretty")(options "")'
                '(descr "FUJISOKU SRAM Utility shield"))\n)\n')

# J1: キー付きの MIL メスソケット (基板用 2x20、2.54 mm)
FP_SOCKET = 'MIL_Socket_2x20_P2.54mm_Vertical'

def make_socket_footprint():
    """メス (ソケット) の番号の並び: Connector_PinSocket_2.54mm:PinSocket_2x20_P2.54mm_Vertical と同じ
    (1 番 (0, 0)、2 番 (-2.54, 0)、3 番 (0, 2.54) …)。オスのボックスヘッダと向かい合わせに挿さるので、
    上から見た並びはオス (IDC ヘッダ) の左右反転になる。キーは奇数ピンの列の側 (シールドでは奥 = U1 側)。
    挿さるスロットユニットの L 型ボックスヘッダの外形を F.Fab に描き、コートヤードもその大きさにする
    (ヘッダの口はシールドから約 2 mm 上に来るので、その下に背の高い部品を置かない)"""
    stroke = lambda w: [A('stroke'), [A('width'), w], [A('type'), A('solid')]]
    font = [A('effects'), [A('font'), [A('size'), 1, 1], [A('thickness'), 0.15]]]
    def rect(x0, y0, x1, y1, layer, w):
        return [A('fp_rect'), [A('start'), x0, y0], [A('end'), x1, y1], stroke(w), [A('fill'), A('none')],
                [A('layer'), layer], [A('tstamp'), uid('fp')]]
    out = [A('footprint'), FP_SOCKET, [A('version'), A('20221018')], [A('generator'), A('pcbnew')], [A('layer'), 'F.Cu'],
           [A('descr'), 'MIL (IDC) 2x20 female socket for PCB, 2.54 mm, keyed (mates with a 2x20 box header, '
                        'e.g. Hirose HIF3BA-40D-2.54R). Female numbering as Connector_PinSocket_2.54mm:PinSocket_2x20_P2.54mm_Vertical '
                        '(pin 2 at -2.54 mm, i.e. the mirror of the male box header). '
                        'Key on the odd-pin side. F.Fab also shows the mated right-angle box header.'],
           [A('tags'), 'MIL IDC socket female 2x20 keyed'], [A('attr'), A('through_hole')],
           [A('fp_text'), A('reference'), 'REF**', [A('at'), -1.27, -6.2], [A('layer'), 'F.SilkS'], font, [A('tstamp'), uid('fp')]],
           [A('fp_text'), A('value'), FP_SOCKET, [A('at'), -1.27, 54.6], [A('layer'), 'F.Fab'], font, [A('tstamp'), uid('fp')]]]
    bx0, bx1, by0, by1 = -1.27 - 3.1, -1.27 + 3.1, 24.13 - 27.94, 24.13 + 27.94     # ソケット本体 6.2 x 55.88
    out += [rect(bx0, by0, bx1, by1, 'F.Fab', 0.1), rect(bx0 - 0.11, by0 - 0.11, bx1 + 0.11, by1 + 0.11, 'F.SilkS', 0.12)]
    out += [rect(bx1, 22.13, bx1 + 1.0, 26.13, 'F.Fab', 0.1),                         # キー (奇数ピンの列の側 = +x)
            rect(bx1 + 0.11, 22.02, bx1 + 1.11, 26.24, 'F.SilkS', 0.12)]
    hx0, hx1, hy0, hy1 = -1.27 - 4.425, -1.27 + 4.425, 24.13 - 29.21, 24.13 + 29.21  # 挿さるボックスヘッダ 8.85 x 58.42
    out += [rect(hx0, hy0, hx1, hy1, 'F.Fab', 0.1), rect(hx0 - 0.25, hy0 - 0.25, hx1 + 0.25, hy1 + 0.25, 'F.CrtYd', 0.05)]
    out.append([A('fp_poly'), [A('pts'), [A('xy'), 3.3, -0.6], [A('xy'), 3.3, 0.6], [A('xy'), 2.4, 0]],       # 1 番ピンの印
                stroke(0.12), [A('fill'), A('solid')], [A('layer'), 'F.SilkS'], [A('tstamp'), uid('fp')]])
    for k in range(20):
        for col in range(2):
            n = 2 * k + col + 1
            pad = [A('pad'), str(n), A('thru_hole'), A('roundrect') if n == 1 else A('circle'), [A('at'), -col * 2.54, k * 2.54],
                   [A('size'), 1.7, 1.7], [A('drill'), 1.0], [A('layers'), '*.Cu', '*.Mask']]
            if n == 1: pad.append([A('roundrect_rratio'), 0.147059])
            out.append(pad + [[A('tstamp'), uid('fp')]])
    with open(os.path.join(SH, 'FSU.pretty', FP_SOCKET + '.kicad_mod'), 'w', encoding='utf-8') as f:
        f.write(dump(out) + '\n')

def _fp_head(name, descr, tags, ref_at, val_at):
    font = [A('effects'), [A('font'), [A('size'), 1, 1], [A('thickness'), 0.15]]]
    return [A('footprint'), name, [A('version'), A('20221018')], [A('generator'), A('pcbnew')], [A('layer'), 'F.Cu'],
            [A('descr'), descr], [A('tags'), tags], [A('attr'), A('through_hole')],
            [A('fp_text'), A('reference'), 'REF**', [A('at')] + list(ref_at), [A('layer'), 'F.SilkS'], font, [A('tstamp'), uid('fp')]],
            [A('fp_text'), A('value'), name, [A('at')] + list(val_at), [A('layer'), 'F.Fab'], font, [A('tstamp'), uid('fp')]]]
def _fp_rect(x0, y0, x1, y1, layer, w):
    return [A('fp_rect'), [A('start'), x0, y0], [A('end'), x1, y1], [A('stroke'), [A('width'), w], [A('type'), A('solid')]],
            [A('fill'), A('none')], [A('layer'), layer], [A('tstamp'), uid('fp')]]
def _fp_line(x0, y0, x1, y1, layer, w):
    return [A('fp_line'), [A('start'), x0, y0], [A('end'), x1, y1], [A('stroke'), [A('width'), w], [A('type'), A('solid')]],
            [A('layer'), layer], [A('tstamp'), uid('fp')]]
def _fp_pad(n, x, y, size, drill, square=False):
    pad = [A('pad'), str(n), A('thru_hole'), A('rect') if square else A('circle'), [A('at'), x, y],
           [A('size'), size, size], [A('drill'), drill], [A('layers'), '*.Cu', '*.Mask'], [A('tstamp'), uid('fp')]]
    return pad
def _fp_write(name, node):
    with open(os.path.join(SH, 'FSU.pretty', name + '.kicad_mod'), 'w', encoding='utf-8') as f:
        f.write(dump(node) + '\n')

FP_TXS = 'AE-TXS0104E-BO'
def make_txs_footprint():
    """秋月 129507 (AE-TXS0104E-BO、TI TXS0104E) 4 ビット双方向レベル変換モジュール。DIP12 相当 (2.54 mm、列の間 7.62 mm)、
    基板 約 15 x 10 mm。部品面 (ピン名) を上、A の列を下にしたとき:
      下の列 左から 1 VA, 2 A1, 3 A2, 4 A3, 5 A4, 6 OE (1 番 VA が四角いパッド)
      上の列 左から 12 VB, 11 B1, 10 B2, 9 B3, 8 B4, 7 GND
    OE はモジュールの 10 kΩ でプルダウン (High で動く)。A = VCCA 1.65-3.6 V、B = VCCB 2.3-5.5 V (VCCA ≦ VCCB)"""
    out = _fp_head(FP_TXS, 'Akizuki 129507 AE-TXS0104E-BO (TI TXS0104E) 4-bit bidirectional level translator module, '
                   'DIP12 (2.54 mm, rows 7.62 mm), board about 15 x 10 mm. Names up, A row at the bottom: '
                   '1 VA 2 A1 3 A2 4 A3 5 A4 6 OE (left to right), 12 VB 11 B1 10 B2 9 B3 8 B4 7 GND (top row).',
                   'level translator TXS0104E module', (6.35, -10.0), (6.35, 2.4))
    bx0, by0, bx1, by1 = -1.2, -7.62 - 1.1, 12.7 + 1.2, 1.1
    out += [_fp_rect(bx0, by0, bx1, by1, 'F.Fab', 0.1), _fp_rect(bx0 - 0.11, by0 - 0.11, bx1 + 0.11, by1 + 0.11, 'F.SilkS', 0.12),
            _fp_rect(bx0 - 0.1, by0 - 0.1, bx1 + 0.1, by1 + 0.1, 'F.CrtYd', 0.05)]
    for k in range(6):
        out.append(_fp_pad(1 + k, k * 2.54, 0, 1.7, 1.0, square=(k == 0)))        # A の列 (VA A1-A4 OE)
        out.append(_fp_pad(12 - k, k * 2.54, -7.62, 1.7, 1.0))                     # B の列 (VB B1-B4 GND)
    _fp_write(FP_TXS, out)

FP_DROK = 'DROK_Buck_Mini_1x05_Flat'
def make_drok_footprint():
    """DROK 降圧コンバーター (19.5 x 14 mm、5 ピン 2.54 mm: 1 EN, 2 IN+, 3 IN-, 4 OUT-, 5 OUT+) を
    1x5 のピンヘッダで寝かせて付ける (部品面が上、裏のパッド A / 3.3V は基板側)。ピンは 14 mm の辺に並び、
    モジュールの基板はピンの列から -y 側に 19.5 mm 広がる (ピンの中心から端まで 1.3 mm と見積もった)"""
    out = _fp_head(FP_DROK, 'DROK mini buck converter module (19.5 x 14 mm, 4.5-20V in, 3A) lying flat on a 1x5 2.54 mm pin header, '
                   'components up. Pins 1 EN, 2 IN+, 3 IN-, 4 OUT-, 5 OUT+ along the 14 mm edge; the module extends 18.2 mm to -y.',
                   'buck converter DROK module flat', (5.08, -9.0), (5.08, -11.0))
    out += [_fp_rect(-1.92, -18.2, 12.08, 1.3, 'F.Fab', 0.1), _fp_rect(-2.03, -18.31, 12.19, 1.41, 'F.SilkS', 0.12),
            _fp_rect(-2.07, -18.35, 12.23, 1.45, 'F.CrtYd', 0.05)]
    for k in range(5):
        out.append(_fp_pad(1 + k, k * 2.54, 0, 1.7, 1.0, square=(k == 0)))
    _fp_write(FP_DROK, out)

FP_GROVE = 'Grove_4P_2.0mm_Horizontal'
def make_grove_footprint():
    """Grove 4 ピン L 型 (Seeed 110990037、秋月 112634)。2.0 mm ピッチ。本体 10 x 9.8 mm、口は -y 側。
    1 SCL, 2 SDA, 3 VCC, 4 GND (Seeed の GROVE-HW4-2.0-90D と同じ並び)。口の側は基板の端に合わせるのでシルクを描かない"""
    out = _fp_head(FP_GROVE, 'Grove 4-pin 2.0 mm right-angle THT connector (Seeed 110990037 / Akizuki 112634). '
                   'Pads as Seeed GROVE-HW4-2.0-90D. Opening on the -y side.', 'Grove connector 4P 2.0mm 90D',
                   (0, -6.2), (0, 6.6))
    out += [_fp_rect(-5, -4.9, 5, 4.9, 'F.Fab', 0.1), _fp_rect(-5.25, -5.15, 5.25, 5.15, 'F.CrtYd', 0.05),
            _fp_line(-5.11, -3.6, -5.11, 5.01, 'F.SilkS', 0.12), _fp_line(-5.11, 5.01, 5.11, 5.01, 'F.SilkS', 0.12),
            _fp_line(5.11, 5.01, 5.11, -3.6, 'F.SilkS', 0.12)]
    for i, x in enumerate((-3.0, -1.0, 1.0, 3.0)):
        out.append(_fp_pad(1 + i, x, 3.2, 1.4, 0.8, square=(i == 0)))
    _fp_write(FP_GROVE, out)

# ---------------------------------------------------------------------------------------------
# 2. ネットリスト
# ---------------------------------------------------------------------------------------------
def read_netlist():
    net = os.path.join(SH, NAME + '.net')
    subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadsexpr', '-o', net, SCH],
                   check=True, stdout=subprocess.DEVNULL)
    root = parse(open(net, encoding='utf-8').read())[0]
    os.remove(net)
    comps = {}
    for c in find(find(root, 'components')[0], 'comp'):
        ref = find(c, 'ref')[0][1]
        comps[ref] = {'value': find(c, 'value')[0][1], 'footprint': find(c, 'footprint')[0][1],
                      'tstamp': find(c, 'tstamps')[0][1]}
    pinnet = {}
    for n in find(find(root, 'nets')[0], 'net'):
        name = find(n, 'name')[0][1]
        nodes = [(find(nd, 'ref')[0][1], find(nd, 'pin')[0][1]) for nd in find(n, 'node')]
        if len(nodes) < 2: continue                  # 未接続のピン
        for nd in nodes: pinnet[nd] = name
    return comps, pinnet

# ---------------------------------------------------------------------------------------------
# 3. プロジェクトファイル (設計ルールとネットクラス)
# ---------------------------------------------------------------------------------------------
def write_project():
    # まず別のプロセスで KiCad に既定のプロジェクトファイルを作らせ、それを書き換える
    if os.path.exists(PRO): os.remove(PRO)
    code = 'import pcbnew,sys; b=pcbnew.NewBoard(sys.argv[1]); pcbnew.SaveBoard(sys.argv[1], b)'
    subprocess.run([sys.executable, '-c', code, PCB], check=True)
    pro = json.load(open(PRO))
    ds = pro['board']['design_settings']
    ds['rules'].update({'min_clearance': 0.2, 'min_track_width': 0.2, 'min_via_diameter': 0.6,
                        'min_through_hole_diameter': 0.3, 'min_via_annular_width': 0.13,
                        'min_copper_edge_clearance': 0.5, 'min_hole_clearance': 0.25, 'min_hole_to_hole': 0.25,
                        'min_silk_clearance': 0.0, 'min_text_height': 0.8, 'min_text_thickness': 0.12,
                        'min_resolved_spokes': 1})   # GND のピンは配線でもつながっているので、ベタへの足は 1 本でよい
    ds['track_widths'] = [0.0, TRACK, POWER_TRACK, 1.0]
    ds['via_dimensions'] = [{'diameter': 0.0, 'drill': 0.0}, {'diameter': VIA, 'drill': VIA_DRILL}]
    # 部品番号などの文字がシルクの枠に少し重なるのは注意 (warning) のままにする
    sev = ds.setdefault('rule_severities', {})
    sev.update({'silk_overlap': 'warning', 'silk_over_copper': 'warning', 'lib_footprint_issues': 'ignore',
                'lib_footprint_mismatch': 'ignore'})
    base = dict(pro['net_settings']['classes'][0]) if pro['net_settings'].get('classes') else {}
    base.update({'name': 'Default', 'clearance': CLEAR, 'track_width': TRACK, 'via_diameter': VIA, 'via_drill': VIA_DRILL})
    power = dict(base); power.update({'name': 'Power', 'track_width': POWER_TRACK})
    pro['net_settings']['classes'] = [base, power]
    pro['net_settings']['netclass_patterns'] = [{'netclass': 'Power', 'pattern': '+5V'}, {'netclass': 'Power', 'pattern': 'GND'}]   # +3V3 (SD だけ、100 mA 程度) は 0.3 mm
    pro['meta']['filename'] = NAME + '.kicad_pro'
    with open(PRO, 'w') as f: json.dump(pro, f, indent=2); f.write('\n')
    os.remove(PCB)

# ---------------------------------------------------------------------------------------------
# 4. 配置
# ---------------------------------------------------------------------------------------------
# 置き方 (部品の 1 番ピンの位置と向き)。向きは KiCad の回転 (反時計回り、度)。
#   DIP を 90 度: 1 番ピンが左下、1-14 番が下の列を右へ。270 度: 1 番ピンが右上、1-14 番が上の列を左へ。
#   ボックスヘッダを 270 度: 1 番ピンが右端、奇数ピンが上の列、偶数ピンが下の列。
# 避ける場所: DC ジャックの上 (x < 13.5, y < 13.5)、ICSP の上 (61.5 < x < 68.58, 22 < y < 34)、取り付け穴の周り
# x > 68.58 は Arduino の外 (広げた部分): Grove・SD 用レベル変換 (U4)・SD の XH (J2)・3.3 V (U5、DROK 降圧コンバーター、寝かせる) を置く
# 広げた部分の左に 5 V の SPI ピンヘッダ (J5)、右に寝かせた U5。
# (U2 を U1 と同じ x に寄せる案は、J1 と U2 の間の配線が混んで引き切れなかったので、元の位置のまま)
LAYOUT = {
    'A1': (0, 0, 0),
    'J1': (7.62, 26.67, 90),       # カード用 40 ピンのメスソケット。1 番 (F2) が左上、2 番 (F1) が左下、キーは奥 (U1 側)
    'U1': (17.78, 36.83, 90),      # MCP23S17 ch6 (アドレス)。1 番ピンが左下 (VDD / VSS が J1 側の列)
    'U2': (58.42, 15.24, 270),     # MCP23S17 ch7 (データ・制御)。1 番ピンが右上 (VDD / VSS が J1 側の列)
    'U3': (5.08, 36.83, 90),       # 23LC512
    'J2': (83.4, 43.64, 180),      # SD (SPI) 用 XH 7 ピン L 型。口を上の端に向ける。1 番が右端。
                                   # 左から 5V GND CS(D7) SCK MOSI MISO 3V3: U4 の A の列 (OE A4 A3 A2 A1 VA) の真上に並べ、5V は空きのある左端
    'U4': (83.6, 39.37, 180),      # 秋月 129507 (ピン名が上、180 度)。1 番 VA が右上。上の列 = A (3.3 V、OE A4 A3 A2 A1 VA)、下の列 = B (5 V)
    'U5': (73.94, 11.90, 0),       # DROK 降圧コンバーター (3.3 V)。1x5 ヘッダで寝かせる (部品面が上)。ピンは下の端 (Grove 側) に横
                                   # (左から EN IN+ IN- OUT- OUT+)、モジュールは上へ (x 72.0〜86.0、y 10.6〜30.1)
    'J4': (80.80, 4.90, 180),      # Grove (I2C、5 V、LCD もここ)。口を下の端に向ける
    'J5': (69.85, 27.94, 0),       # 5 V の SPI ピンヘッダ 1x7 (1 番 GND が上、下へ 5V MISO MOSI SCK CS=D7 CS2=D10)。ICSP の右
    'R1': (13.97, 17.78, 0),       # BATT-DET のプルダウン
    'C4': (17.00, 10.16, 0),       # 10u (カードの電源)
    'C3': (5.08, 47.70, 0),        # U3 のパスコン
}

def cap_for(board, ic_ref, cap_ref, inner_y, outer_y, inner_row_y):
    """MCP23S17 の VDD (9) / VSS (10) ピンのすぐ横にパスコンを置く位置を返す"""
    fp = board.FindFootprintByReference(ic_ref)
    p9 = [p for p in fp.Pads() if p.GetNumber() == '9'][0].GetPosition()
    p10 = [p for p in fp.Pads() if p.GetNumber() == '10'][0].GetPosition()
    x9, y9 = to_real(p9); x10, _y = to_real(p10)
    y = inner_y if abs(y9 - inner_row_y) < 0.1 else outer_y
    return (x9, y, 0 if x10 > x9 else 180)

X0, Y0 = 100.0, 130.0      # Arduino の基板の左下を KiCad の座標のここに置く
def P(x, y):
    import pcbnew
    return pcbnew.VECTOR2I(pcbnew.FromMM(X0 + x), pcbnew.FromMM(Y0 - y))
def to_real(v):
    import pcbnew
    return round(pcbnew.ToMM(v.x) - X0, 4), round(Y0 - pcbnew.ToMM(v.y), 4)

def build_board(comps, pinnet):
    import pcbnew
    board = pcbnew.NewBoard(PCB)
    ds = board.GetDesignSettings()
    ds.SetCopperLayerCount(2)
    ds.SetAuxOrigin(P(0, 0))          # ガーバーとドリルの原点 = 基板の左下
    ds.SetGridOrigin(P(0, 0))
    nets = {}
    for name in sorted(set(pinnet.values())):
        ni = pcbnew.NETINFO_ITEM(board, name)
        board.Add(ni)
        nets[name] = ni
    board.SynchronizeNetsAndNetClasses(True)
    for ref in sorted(comps):
        c = comps[ref]
        lib, name = c['footprint'].split(':')
        libpath = os.path.join(SH, 'FSU.pretty') if lib == 'FSU' else os.path.join(FPDIR, lib + '.pretty')
        fp = pcbnew.FootprintLoad(libpath, name)
        assert fp, c['footprint']
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(c['value'])
        fp.SetPath(pcbnew.KIID_PATH('/' + c['tstamp']))
        board.Add(fp)
        for pad in fp.Pads():
            n = pinnet.get((ref, pad.GetNumber()))
            if n: pad.SetNet(nets[n])
    def place(ref, x, y, rot):
        fp = board.FindFootprintByReference(ref)
        fp.SetPosition(P(x, y)); fp.SetOrientationDegrees(rot)
    for ref, (x, y, rot) in LAYOUT.items(): place(ref, x, y, rot)
    # パスコン (足の間隔 5 mm): U1・U2 とも J1 側 (VDD / VSS のある列の外)。
    # U2 と Arduino の電源ヘッダの間は 2.3 mm しかなく、5 mm 間隔のパスコンが入らないので U2 は 270 度にした
    place('C1', *cap_for(board, 'U1', 'C1', inner_y=33.3, outer_y=47.7, inner_row_y=36.83))
    # (J1 は 1 番ピンが左上で固定。U1 の向きは自動配線で比べてビアが少ないものにした)
    place('C2', *cap_for(board, 'U2', 'C2', inner_y=18.6, outer_y=4.95, inner_row_y=15.24))
    return board, nets

def finish_text(board):
    """部品番号の位置を整え、シルクに説明を書く"""
    import pcbnew
    def ref_at(ref, x, y, size=1.0, angle=0):
        fp = board.FindFootprintByReference(ref)
        t = fp.Reference(); t.SetPosition(P(x, y))
        t.SetTextAngleDegrees((angle - fp.GetOrientationDegrees()) % 360)   # 文字の角度は部品の向きからの相対
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size))); t.SetTextThickness(pcbnew.FromMM(0.15))
        fp.Value().SetVisible(False)
    def silk(text, x, y, size=1.0, layer=None, just='center', angle=0, bold=False):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(text); t.SetPosition(P(x, y))
        t.SetLayer(pcbnew.F_SilkS if layer is None else layer)
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size)))
        t.SetTextThickness(pcbnew.FromMM(size * (0.2 if bold else 0.15)))
        t.SetHorizJustify({'left': pcbnew.GR_TEXT_H_ALIGN_LEFT, 'right': pcbnew.GR_TEXT_H_ALIGN_RIGHT,
                           'center': pcbnew.GR_TEXT_H_ALIGN_CENTER}[just])
        t.SetTextAngleDegrees(angle)
        if layer == pcbnew.B_SilkS: t.SetMirrored(True)
        board.Add(t)
    # 部品番号: IC はソケットの中、他は部品の横
    ref_at('U1', 34.29, 40.64); ref_at('U2', 41.91, 11.43); ref_at('U3', 8.89, 40.64)
    ref_at('A1', 2.5, 51.3, 0.8)
    ref_at('J1', 62.6, 30.6); ref_at('J2', 61.6, 48.6, 0.8); ref_at('J5', 62.5, 21.6, 0.8)
    ref_at('U4', 68.75, 38.6, 0.8, 90); ref_at('U5', 79.0, 22.0, 1.0); ref_at('J4', 71.5, 8.6, 0.8)
    ref_at('C3', 3.2, 47.7); ref_at('C4', 18.0, 13.9); ref_at('R1', 17.78, 17.78, 0.8)
    for ref in ('C1', 'C2'):        # パスコンの番号は左のパッドのさらに左
        pads = [to_real(p.GetPosition()) for p in board.FindFootprintByReference(ref).Pads()]
        x, y = min(pads)
        ref_at(ref, x - 1.9, y)
    for ref in ('J1', 'J2', 'J5', 'J4', 'R1', 'C1', 'C2', 'C3', 'C4', 'U4', 'U5'):
        board.FindFootprintByReference(ref).Value().SetVisible(False)
    # 中身の説明 (IC の中)
    silk('MCP23S17 ch6 ADDR', 34.29, 39.0, 0.8)
    silk('MCP23S17 ch7 DATA', 41.91, 9.8, 0.8)
    silk('23LC512', 8.89, 39.0, 0.8)
    # コネクタのピン名
    # SD (J2、XH): 表は J2 の左に名前、裏に各ピンの名前 (J2 の本体で表には書く場所が無い)
    silk('SD  CS=D7', 61.6, 47.1, 0.8)
    jx = LAYOUT['J2'][0]
    for i, s in enumerate(['3V3', 'MISO', 'MOSI', 'SCK', 'CS=D7', 'GND', '5V']):   # 1 番 (右端) から左へ
        silk(s, jx - 2.5 * i, 47.6, 0.8, pcbnew.B_SilkS, angle=90)
    # U4: 2 列の間にピン名を縦書きで (180 度なので左端が OE / GND)
    xa = LAYOUT['U4'][0] - 12.7; ya = LAYOUT['U4'][1]
    for i, (a, b) in enumerate([('OE', 'GND'), ('A4', 'B4'), ('A3', 'B3'), ('A2', 'B2'), ('A1', 'B1'), ('VA', 'VB')]):
        silk(a, xa + 2.54 * i, ya - 2.45, 0.8, angle=90)
        silk(b, xa + 2.54 * i, ya - 5.45, 0.8, angle=90)
    silk('OE=D8', 68.75, 32.6, 0.8, angle=90)
    ux, uy = LAYOUT['U5'][0], LAYOUT['U5'][1]
    for i, s in enumerate(['EN', 'IN+', 'IN-', 'OUT-', 'OUT+']):   # 寝かせた U5: ピンの上に名前 (左から)
        silk(s, ux + 2.54 * i, uy + 1.5, 0.8, just='left', angle=90)
    silk('DROK 3V3', 79.0, 20.4, 0.8)
    silk('parts up', 79.0, 18.9, 0.8)
    silk('GROVE', 71.5, 7.0, 0.8)
    silk('I2C 5V', 71.5, 5.5, 0.8)
    silk('LCD', 71.5, 4.0, 0.8)
    jx5, jy5 = LAYOUT['J5'][0], LAYOUT['J5'][1]
    for i, s in enumerate(['GND', '5V', 'MISO', 'MOSI', 'SCK', 'CS=D7', 'CS2=D10']):   # J5: 1 番 (上) から下へ
        silk(s, jx5 - 1.5, jy5 - 2.54 * i, 0.8, just='right')
    silk('SPI 5V', 62.5, 20.1, 0.8)
    silk('KEY', 31.75, 30.7, 0.8)                     # J1 のキー (奥)
    silk('CARD', 61.9, 28.9, 0.8, just='left')
    silk('1=F2', 9.0, 30.0, 0.8, just='left')        # 1 番ピン (左上) の ▼ の右
    silk('2=F1', 7.62, 21.2, 0.8)                     # 2 番ピン (左下) の下
    silk('Powered by\nCheeky-Smokey', 1.6, 6.4, 1.0, just='left')   # 左下 (取り付け穴の上、C4 の左)
    # 裏面: 名前と説明 (パッドの列の間のすき間に書く)
    B = pcbnew.B_SilkS
    silk('FUJISOKU SRAM Utility shield rev 2.2', 34.3, 31.5, 1.0, B, bold=True)   # C1 のパッド (y 33.3) の下
    silk('github.com/cheeky-smokey/FUJISOKU-SRAM-Utility', 34.3, 29.7, 0.8, B)
    silk('J1: slot unit plugs in directly (keyed, key = U1 side)', 40.6, 21.45, 0.8, B)
    silk('pin 1=F2 2=F1 3=F4 4=F3 ... 37=F38 38=F37, 39/40 NC', 40.6, 20.0, 0.8, B)

def edge_cuts(board):
    import pcbnew
    pts = OUTLINE + [OUTLINE[0]]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(P(x1, y1)); s.SetEnd(P(x2, y2))
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(pcbnew.FromMM(0.1))
        board.Add(s)

def gnd_zones(board, nets):
    import pcbnew
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(nets['GND'])
        z.SetLocalClearance(pcbnew.FromMM(0.3))
        z.SetMinThickness(pcbnew.FromMM(0.25))
        z.SetThermalReliefGap(pcbnew.FromMM(0.5))
        z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.5))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        z.SetAssignedPriority(0)
        z.SetZoneName('GND_' + ('top' if layer == pcbnew.F_Cu else 'bottom'))
        ol = z.Outline(); ol.NewOutline()
        for (x, y) in OUTLINE: ol.Append(P(x, y))
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())

# ---------------------------------------------------------------------------------------------
# 5. 自動配線 (Freerouting) とその結果の取り込み
# ---------------------------------------------------------------------------------------------
def edge_keepout(board, w=0.3):
    """基板の端に沿って幅 w の配線・ビア禁止の帯を置く (Freerouting が端との間隔 0.5 mm を守るように)。
    帯の内側にクリアランス 0.25 mm が加わるので、配線もビアも端から 0.5 mm 以上離れる"""
    import pcbnew
    ls = pcbnew.LSET(); ls.AddLayer(pcbnew.F_Cu); ls.AddLayer(pcbnew.B_Cu)
    for (x0, y0, x1, y1) in ((0, 0, BOARD_W, w), (0, BOARD_H - w, BOARD_W, BOARD_H),
                             (0, 0, w, BOARD_H), (BOARD_W - w, 0, BOARD_W, BOARD_H)):
        z = pcbnew.ZONE(board)
        z.SetIsRuleArea(True); z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True)
        z.SetDoNotAllowCopperPour(False); z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
        z.SetLayerSet(ls)
        ol = z.Outline(); ol.NewOutline()
        for (x, y) in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)): ol.Append(P(x, y))
        board.Add(z)

def autoroute(board, passes=60):
    import pcbnew, tempfile
    if not any(z.GetIsRuleArea() for z in board.Zones()): edge_keepout(board)
    work = tempfile.mkdtemp(prefix='fsu_route_')    # Freerouting はログなどを作業フォルダに作るので別の場所で動かす
    dsn = os.path.join(work, NAME + '.dsn'); ses = os.path.join(work, NAME + '.ses')
    assert pcbnew.ExportSpecctraDSN(board, dsn), 'DSN export failed'
    cmd = ['java', '-jar', FREEROUTING, '-de', dsn, '-do', ses, '-mp', str(passes), '-mt', '1', '-da']
    if not os.environ.get('DISPLAY'): cmd = ['xvfb-run', '-a'] + cmd
    log = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, cwd=work)
    if not os.path.exists(ses):
        print(log.stdout[-3000:], log.stderr[-3000:]); raise SystemExit('Freerouting failed')
    for line in (log.stdout + log.stderr).splitlines():
        if re.search(r'unrouted|completed', line, re.I): print('  freerouting:', line.split('INFO')[-1].strip()[:160])
    n = import_ses(board, ses)
    shutil.rmtree(work, ignore_errors=True)
    return n

def import_ses(board, path):
    """Specctra のセッションファイルの配線とビアを基板に入れる (KiCad 7 の pcbnew モジュールには
    画面無しで使える取り込み関数が無いので自分で読む)。DSN の座標は y が上向き。"""
    import pcbnew
    root = parse(open(path, encoding='utf-8').read())[0]
    routes = find(root, 'routes')[0]
    res = find(routes, 'resolution')[0]
    unit = {'um': 1000.0, 'mm': 1e6, 'mil': 25400.0, 'inch': 25.4e6}[res[1]] / float(res[2])   # 1 単位 = ? nm
    lay = {'F.Cu': pcbnew.F_Cu, 'B.Cu': pcbnew.B_Cu}
    vias = {}
    for ps in find(find(routes, 'library_out')[0], 'padstack') if find(routes, 'library_out') else []:
        m = re.search(r'_(\d+):(\d+)_um', ps[1])
        vias[ps[1]] = (int(m.group(1)) * 1000, int(m.group(2)) * 1000) if m else (pcbnew.FromMM(VIA), pcbnew.FromMM(VIA_DRILL))
    count = 0
    netmap = {str(k): v for k, v in board.GetNetsByName().items()}
    for n in find(find(routes, 'network_out')[0], 'net'):
        ni = netmap[str(n[1])]
        for w in find(n, 'wire'):
            for pth in find(w, 'path'):
                layer, width = pth[1], float(pth[2]) * unit
                xy = [float(v) * unit for v in pth[3:] if not isinstance(v, list)]
                pts = [pcbnew.VECTOR2I(int(round(xy[i])), int(round(-xy[i + 1]))) for i in range(0, len(xy) - 1, 2)]
                for a, b in zip(pts, pts[1:]):
                    t = pcbnew.PCB_TRACK(board)
                    t.SetStart(a); t.SetEnd(b); t.SetWidth(int(round(width)))
                    t.SetLayer(lay[layer]); t.SetNet(ni)
                    board.Add(t); count += 1
        for v in find(n, 'via'):
            size, drill = vias.get(v[1], (pcbnew.FromMM(VIA), pcbnew.FromMM(VIA_DRILL)))
            via = pcbnew.PCB_VIA(board)
            via.SetPosition(pcbnew.VECTOR2I(int(round(float(v[2]) * unit)), int(round(-float(v[3]) * unit))))
            via.SetWidth(size); via.SetDrill(drill)
            via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); via.SetViaType(pcbnew.VIATYPE_THROUGH)
            via.SetNet(ni)
            board.Add(via); count += 1
    return count

# ---------------------------------------------------------------------------------------------
# 6. 確認と書き出し
# ---------------------------------------------------------------------------------------------
def run_drc(board):
    import pcbnew
    rpt = os.path.join(SH, 'drc_report.txt')
    pcbnew.WriteDRCReport(board, rpt, pcbnew.EDA_UNITS_MILLIMETRES, True)
    text = open(rpt, encoding='utf-8').read()
    text = re.sub(r'^\*\* Created on .*$', '** Created by gen_pcb.py', text, flags=re.M)
    text = text.replace(SH + os.sep, '')
    open(rpt, 'w', encoding='utf-8').write(text)
    viol = re.search(r'\*\* Found (\d+) DRC violations', text)
    unc = re.search(r'\*\* Found (\d+) unconnected pads', text)
    return int(viol.group(1)) if viol else -1, int(unc.group(1)) if unc else -1, text

def check_board_nets(board):
    """基板の銅のつながり (パッドのネット) を check_netlist.py --shield で仕様書の表と照らし合わせる"""
    import pcbnew
    nets = {}
    for p in board.GetPads():
        if p.GetNetCode() > 0:
            nets.setdefault(p.GetNetname(), []).append((p.GetParent().GetReference(), p.GetNumber()))
    sx = [A('export'), [A('nets')] + [[A('net'), [A('name'), n]] + [[A('node'), [A('ref'), r], [A('pin'), pin]] for r, pin in sorted(v)]
                                      for n, v in sorted(nets.items())]]
    path = os.path.join(SH, '_board_nets.net')
    open(path, 'w', encoding='utf-8').write(dump(sx) + '\n')
    r = subprocess.run([sys.executable, os.path.join(HERE, 'check_netlist.py'), '--shield', path], capture_output=True, text=True)
    os.remove(path)
    return r.returncode == 0, r.stdout.strip()

def export_outputs():
    gdir = os.path.join(SH, 'gerber')
    shutil.rmtree(gdir, ignore_errors=True); os.makedirs(gdir)
    tmp = os.path.join(gdir, 'tmp'); os.makedirs(tmp)
    subprocess.run(['kicad-cli', 'pcb', 'export', 'gerbers', '--output', tmp + os.sep,
                    '--layers', 'F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts',
                    '--subtract-soldermask', '--use-drill-file-origin', PCB], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(['kicad-cli', 'pcb', 'export', 'drill', '--output', tmp + os.sep, '--format', 'excellon',
                    '--drill-origin', 'plot', '--excellon-units', 'mm', '--excellon-separate-th', PCB],
                   check=True, stdout=subprocess.DEVNULL)
    import zipfile
    zpath = os.path.join(gdir, NAME + '_gerber.zip')
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(tmp)):
            info = zipfile.ZipInfo(f, date_time=(2026, 11, 13, 0, 0, 0))   # 毎回同じ zip になるように
            info.compress_type = zipfile.ZIP_DEFLATED
            data = open(os.path.join(tmp, f), 'rb').read()
            fixed = b'2026-11-13T00:00:00+00:00'      # 作成日時を固定 (作り直しても差分が出ないように)
            data = re.sub(rb'(G04 #@! TF\.CreationDate,|; #@! TF\.CreationDate,|%TF\.CreationDate,)[^*\n]*', rb'\g<1>' + fixed, data)
            data = re.sub(rb'("CreationDate":\s*")[^"]*', rb'\g<1>' + fixed, data)
            data = re.sub(rb'(G04 Created by KiCad \([^)]*\) date )[^*\n]*', rb'\g<1>2026-11-13 00:00:00', data)
            data = re.sub(rb'(; DRILL file \{[^}]*\} date )[^\n]*', rb'\g<1>2026-11-13 00:00:00', data)
            z.writestr(info, data)
    shutil.rmtree(tmp)
    # 原寸の PDF (A4 に 100 % で印刷して Arduino を重ね、ピンの位置を確かめる用)
    subprocess.run(['kicad-cli', 'pcb', 'export', 'pdf', '--output', os.path.join(SH, NAME + '_1to1.pdf'),
                    '--layers', 'Edge.Cuts,F.Mask,F.SilkS', '--black-and-white', PCB], check=True, stdout=subprocess.DEVNULL)
    return zpath

def render_png(board, width=1600):
    """確認用の画像 (表と裏、基板メーカーで作ったときの見た目に近い色)。
    層ごとに白黒の SVG を書き出して rsvg-convert で画像にし、緑のレジスト・金色のパッド・白いシルクで重ねる。
    穴は基板のデータから描く。裏は左右反転 (裏から見た向き)"""
    import pcbnew
    from PIL import Image, ImageDraw, ImageChops
    tmp = os.path.join(SH, '_render'); os.makedirs(tmp, exist_ok=True)
    def raster(layer, mirror):
        svg = os.path.join(tmp, layer + '.svg'); png = os.path.join(tmp, layer + ('_m' if mirror else '') + '.png')
        cmd = ['kicad-cli', 'pcb', 'export', 'svg', '--output', svg, '--layers', layer, '--black-and-white',
               '--page-size-mode', '2', '--exclude-drawing-sheet', '--drill-shape-opt', '0']
        if mirror: cmd.append('--mirror')
        subprocess.run(cmd + [PCB], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(['rsvg-convert', '-w', str(width), svg, '-o', png], check=True)
        im = Image.open(png).convert('RGBA')
        a = im.getchannel('A').point(lambda v: 255 if v > 100 else 0)
        return a                                    # 描かれている所 = 255
    holes = [(to_real(p.GetPosition()), pcbnew.ToMM(p.GetDrillSize().x)) for p in board.GetPads() if p.GetDrillSize().x > 0]
    holes += [(to_real(v.GetPosition()), pcbnew.ToMM(v.GetDrillValue())) for v in board.GetTracks() if v.GetClass() == 'PCB_VIA']
    out = []
    for side, cu, mask, silk in (('top', 'F.Cu', 'F.Mask', 'F.SilkS'), ('bottom', 'B.Cu', 'B.Mask', 'B.SilkS')):
        mirror = side == 'bottom'
        edge = raster('Edge.Cuts', mirror)
        W, H = edge.size
        # 外側を塗りつぶして基板の範囲を求める
        fill = Image.new('L', (W + 2, H + 2), 0); fill.paste(edge, (1, 1))
        ImageDraw.floodfill(fill, (0, 0), 128)
        board_m = fill.crop((1, 1, W + 1, H + 1)).point(lambda v: 0 if v == 128 else 255)
        bb = edge.getbbox()                         # 外形の線の範囲 = 0..BOARD_W, 0..BOARD_H
        sx = (bb[2] - bb[0]) / BOARD_W; sy = (bb[3] - bb[1]) / BOARD_H
        def px(x, y):
            if mirror: x = BOARD_W - x
            return bb[0] + x * sx, bb[1] + (BOARD_H - y) * sy
        cu_m, mask_m, silk_m = raster(cu, mirror), raster(mask, mirror), raster(silk, mirror)
        img = Image.new('RGB', (W, H), (255, 255, 255))
        img.paste((22, 92, 50), mask=board_m)                                   # レジスト (緑)
        img.paste((44, 128, 72), mask=ImageChops.multiply(cu_m, board_m))       # レジストの下の銅
        pad = ImageChops.multiply(cu_m, mask_m)
        img.paste((214, 172, 80), mask=pad)                                     # むき出しのパッド
        img.paste((245, 245, 240), mask=ImageChops.multiply(silk_m, ImageChops.invert(mask_m)))  # シルク
        d = ImageDraw.Draw(img)
        for (x, y), dia in holes + [((hx, hy), 3.2) for (hx, hy) in UNO_HOLES]:
            cx, cy = px(x, y); r = dia / 2 * sx
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(40, 40, 40))
        path = os.path.join(SH, '%s_%s.png' % (NAME, side))
        m = 12                                       # 基板の周りだけ残す
        img.crop((max(bb[0] - m, 0), max(bb[1] - m, 0), min(bb[2] + m, W), min(bb[3] + m, H))).save(path, optimize=True)
        out.append(path)
    shutil.rmtree(tmp)
    return out

def retext():
    """配線はそのままで、シルクの文字だけ書き直して出力し直す (python3 gen_pcb.py --retext)"""
    import pcbnew
    board = pcbnew.LoadBoard(PCB)
    old = [d for d in board.GetDrawings() if d.GetClass() == 'PCB_TEXT' and d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS)]
    finish_text(board)   # 先に書く (Remove の後だと FindFootprintByReference が型の無いオブジェクトを返すことがある)
    for d in old: board.Remove(d)
    pcbnew.SaveBoard(PCB, board)
    board = pcbnew.LoadBoard(PCB)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    return board

def main():
    import pcbnew
    os.makedirs(SH, exist_ok=True)
    if '--retext' in sys.argv:
        board = retext()
        viol, unc, _t = run_drc(board)
        print('DRC violations: %d, unconnected: %d' % (viol, unc))
        ok, out = check_board_nets(board)
        print('board nets vs docs/hardware.md:', out.splitlines()[-1])
        if not ok or viol or unc: raise SystemExit(out)
        print('gerber:', os.path.relpath(export_outputs(), HERE))
        for f in render_png(board): print('image:', os.path.relpath(f, HERE))
        return
    make_arduino_footprint()
    make_socket_footprint()
    make_txs_footprint()
    make_grove_footprint()
    make_drok_footprint()
    comps, pinnet = read_netlist()
    write_project()
    # Freerouting は実行ごとに結果が少し変わり、まれに 1 本残すことがあるので、全部つながるまでやり直す
    for attempt in range(5):
        board, nets = build_board(comps, pinnet)
        edge_cuts(board)
        finish_text(board)
        n = autoroute(board, passes=60 + 40 * attempt)
        _v, unc, _t = run_drc(board)
        if unc == 0: break
        print('  %d connection(s) left unrouted, routing again' % unc)
    else:
        raise SystemExit('autorouting did not finish')
    gnd_zones(board, nets)
    pcbnew.SaveBoard(PCB, board)
    board = pcbnew.LoadBoard(PCB)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    viol, unc, _t = run_drc(board)
    print('routed items: %d, DRC violations: %d, unconnected: %d' % (n, viol, unc))
    ok, out = check_board_nets(board)
    print('board nets vs docs/hardware.md:', out.splitlines()[-1])
    if not ok: raise SystemExit(out)
    print('gerber:', os.path.relpath(export_outputs(), HERE))
    for f in render_png(board): print('image:', os.path.relpath(f, HERE))

if __name__ == '__main__':
    main()
