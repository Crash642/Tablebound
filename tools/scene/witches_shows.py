"""B5: which line of «The Seventh Spoon» shows which picture. One table, two files made of it:

    frontend/src/game/scene/witches/shows.json     what the client draws for the name of a show
    tools/scene/stage/witches_spoon/stage.json     the public signals of the server (TABLETOP_STAGE_DIR=tools/scene/stage)
    tools/scene/stage/witches_spoon/looks.json     the looks of the campaign and the open facts the pictures need

    python tools/scene/witches_shows.py [--check]

A show is `map, mode, seconds, places`. A place is a line of the script and the part of the show that belongs to it, in
seconds; no part = the whole of it. Modes:
    small     a gesture on the board and nothing over it
    board     the same, but a review row asked for a show: the board is its accepted place
    focus     a picture over the board, then the board again
    center    the same, larger than a gesture: a meeting
    story     one shot of a story of several lines: its last frame waits for the reader
    plan      a picture that lives as long as its talk (the wooden house)
    ending    a line of an epilogue: the picture waits for the reader
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CAMPAIGN = ROOT / 'backend/content/campaigns/witches_spoon'
CLIENT = ROOT / 'frontend/src/game/scene/witches/shows.json'
STAGE = ROOT / 'tools/scene/stage/witches_spoon'

SHOWS, PLACES = {}, {}
D = 'd:sp.dlg.'
O = 'o:sp.dlg.'


def show(sid, scene, mode, d, *places, **more):
    SHOWS[sid] = {'map': scene, 'mode': mode, 'd': d, **more}
    for p in places:
        ref, a, b = p if isinstance(p, tuple) else (p, None, None)
        for r in ref if isinstance(ref, list) else [ref]:
            put(r, 'sp.show', {'show': sid, **({'from': a, 'to': b} if a is not None else {})})


def put(ref, fx, params=None, **more):
    if any(c['fx'] == fx and c.get('params', {}) == (params or {}) for c in PLACES.get(ref, [])):
        raise SystemExit(f'{ref}: {fx} twice')
    PLACES.setdefault(ref, []).append({'fx': fx, **({'params': params} if params else {}), **more})


# ------------------------------------------------------------------ the wedding
F = D + 'c1.'
for sid, d, ref in (
        ('day', 4, 't:fair/open#0'), ('rim', 2.2, F + 'fed#knock_0'), ('jump', 3.05, F + 'fed#knock_1'), ('gate', 2.55, F + 'fed#knock_3'),
        ('whistle', 2.63, F + 'fed#knock_5'), ('pet', 2.68, F + 'serko#pet_0'), ('ost', 3, F + 'ost#hold_0'),
        ('call', 3, F + 'ost#bone_0'), ('sunset', 3.1, F + 'fed#evening_1'), ('dance', 4, F + 'dance#circle'), ('sing', 3, F + 'swa#start'),
        ('branch', 3, F + 'gil#start'), ('sparStart', 2, O + 'c1.mate#ring/spar#0'), ('sparPair', 2, 't:fair/spar_pair#0'), ('sparWin', 2.6, 't:fair/spar_win#0'),
        ('sparLoss', 2.6, 't:fair/spar_loss#0'), ('sparDraw', 2.6, 't:fair/spar_draw#0'), ('sparIdle', 2.6, 't:fair/spar_idle#0'), ('sparEnd', 2.6, 't:fair/spar_end#0'),
        ('warning', 3, F + 'toast#dropgo_0')):
    show(sid, 'fair', 'small', d, ref)
show('honey', 'fair', 'focus', 5.3, F + 'toast#drop')
put(F + 'serko#whistle_0', 'sp.show', {'show': 'whistle'})
put(O + 'c1.mate#ring/spar2#1', 'sp.show', {'show': 'sparStart'})

# ------------------------------------------------------------------ the house
H = D + 'h.'
show('HA01/0', 'house', 'small', 5.4, 't:house/open#1')
show('HA02/0', 'house', 'small', 4.2, H + 'ser#whist_0')
for n in (1, 2, 3):
    show(f'HA02/{n}', 'house', 'small', 4.2, H + f'ser#bowl{n}_0')
show('HA03/0', 'house', 'small', 5.3, [H + 'fed#boot1_3', H + 'fed#boot2_3'])
show('HA03/1', 'house', 'small', 5.3, H + 'fed#talk')
show('HA04/2', 'house', 'small', 5.8, H + 'kat#win_0')
show('HA04/3', 'house', 'small', 5.8, H + 'stove#near_1')
show('HA04/4', 'house', 'small', 5.8, H + 'kat#blame_1')
show('HA05/0', 'house', 'small', 4.3, H + 'bed#start')
show('HA05/1', 'house', 'small', 4.3, H + 'bed#feel_0')
show('HA05/2', 'house', 'small', 4.3, H + 'bed#feelx0')
show('HA05/3', 'house', 'small', 4.3, [H + 'bed#take1_0', H + 'bed#take2_0'])
show('HA06/0', 'house', 'small', 4.8, H + 'stove#look')
show('HA06/1', 'house', 'small', 4.8, [H + 'stove#hon1_0', H + 'stove#hon2_0'])
show('HA06/2', 'house', 'small', 4.8, H + 'stove#hon3_0')
show('HA06/3', 'house', 'small', 4.8, H + 'stove#dom')
show('HA07/0', 'house', 'focus', 4.6, H + 'stove#hook_1')
show('HA07/1', 'house', 'focus', 4.6, H + 'stove#hookx0')
show('HA08/1', 'house', 'small', 3.6, H + 'cellar#early_0')
show('HA09/0', 'house', 'small', 6.1, H + 'fed#guard_0')
show('HA09/1', 'house', 'small', 6.1, H + 'fed#guard_1')
show('HA09/2', 'house', 'small', 6.1, H + 'fed#guard_2')
show('HA10/0', 'house', 'focus', 5.2, [H + 'fed#conf00_9', H + 'fed#conf01_10', H + 'fed#conf10_9', H + 'fed#conf11_10'])
show('HA10/1', 'house', 'focus', 5.2, ([H + 'fed#cold1_2', H + 'fed#cold2_2'], 0, 2.95), ([H + 'fed#cold1_5', H + 'fed#cold2_5'], 2.95, 5.2))
# the flight: the damper on the board, the room at full size, the roofs; the last one is the place of D10's own shot
show('HA11/0', 'house', 'story', 7.4, (H + 'fed#fly', 0, 1.25), draw='damper')
show('flight', 'house', 'story', 8, H + 'fed#flygo_0', draw='flight', hold=6.72, ground=['HA11/0', 1.25, 4.6])
show('roofs', 'house', 'story', 2.5, H + 'fed#flygo_1', draw='roofs', slot='house.sparks', hold=2.5)
show('HA12/0', 'house', 'small', 5.2, H + 'fed#shake_0')
show('HA12/1', 'house', 'small', 5.2, H + 'fed#shake_1')
show('HA12/2', 'house', 'small', 5.2, H + 'cellar#open_0')

# ------------------------------------------------------------------ the cellar
B = D + 'b.'
show('BE02/0', 'below', 'focus', 5, B + 'box#key_0')
show('BE02/1', 'below', 'small', 5, B + 'box#pry1_0')
show('BE02/2', 'below', 'small', 5, B + 'box#pry2_0')
show('BE02/3', 'below', 'small', 5, B + 'box#pot_0')
show('BE03/0', 'below', 'small', 4.2, B + 'box#pry1x0')
show('BE03/1', 'below', 'small', 4.2, B + 'box#pry2x0')
show('BE03/2', 'below', 'small', 4.2, [B + 'box#frc1x0', B + 'box#frc2x0'])
show('BE03/3', 'below', 'focus', 4.2, B + 'box#key2_0')
show('BE04/0', 'below', 'small', 5.4, [B + 'box#frc1_0', B + 'box#frc2_0'])
show('BE04/1', 'below', 'small', 5.4, B + 'box#rag_0')
# one plan of the wooden house for the whole talk: what stands in the slots is in the name of the line, in the players' own order
show('BE05/0', 'below', 'plan', 5.2, B + 'model#start', hold=4.4)
for n in (1, 2, 3):                      # a word cut into the wood is read, the house stays before the eyes
    put(B + f'model#r{n}_0', 'sp.show', {'show': 'BE05/0', 'from': 4.4, 'to': 4.5})
show('BE06/0', 'below', 'plan', 5.7, hold=4.85)
show('BE07/0', 'below', 'plan', 7.8, hold=6.8)
show('BE07/1', 'below', 'plan', 7.8, B + 'model#open', hold=6.7)
show('BE08/0', 'below', 'plan', 5.4, hold=4.7)

# ------------------------------------------------------------------ the wood
W = D + 'w.'
for sid, d, ref in (('freed', 3.2, 't:wood/freed#0'), ('riddle', 3.2, W + 'grove#rid_0'), ('gift', 3.2, W + 'grove#ribbon_0'), ('twig', 3.2, 't:wood/twig#0'),
                    ('glow', 3.2, 't:wood/glow#0'), ('voices', 3.2, 't:wood/voices#0'), ('chest', 3.2, W + 'hollow#take_0'), ('left', 3, O + 'w.fork#sureleft/left#0'), ('right', 3, O + 'w.fork#sureright/right#0'),
                    ('askL', 3.2, W + 'fork#q3_0'), ('askR', 3.2, W + 'fork#q5_0')):
    show(sid, 'wood', 'small', d, ref)
show('mara', 'wood', 'center', 2.39, O + 'w.fork#sureleft/left#1')
show('deer', 'wood', 'center', 6.5, 'e:sp.event.deer#0', need='ford')
# a pit names itself: where it is and whose foot found it are in the open state of the board, the line only says «now»
show('pitFall', 'wood', 'small', 3.2, 'w:sp.obj.pit#0', at='pit')
show('pitSafe', 'wood', 'small', 3.2, at='pit')
show('pitHelp', 'wood', 'small', 3.2, at='pit')

# ------------------------------------------------------------------ the slope
S = D + 's.'
show('SL01/0', 'slope', 'small', 5.8, 't:slope/open#2')
show('SL01/1', 'slope', 'small', 5.8, S + 'old#take_0')
show('SL02/1', 'slope', 'small', 2.15, S + 'lamp#look_0')
show('SL03/1', 'slope', 'small', 5.4, S + 'mush#trunk_1')
show('SL03/2', 'slope', 'small', 5.4, S + 'mush#bag_1')
show('SL03/3', 'slope', 'small', 5.4, S + 'roost#start')
show('SL03/4', 'slope', 'small', 5.4, S + 'roost#take_0')
show('SL04/0', 'slope', 'small', 6, [S + f'crow#{k}_0' for k in ('kite1', 'kite2', 'kite3', 'kiteq1', 'kiteq2', 'kiteq3')])
show('SL04/1', 'slope', 'small', 6, [S + 'crow#chase_1', S + 'crow#chase2_1'])
show('SL04/2', 'slope', 'small', 6, S + 'crow#chasex1')
show('SL05/0', 'slope', 'small', 4.6, S + 'lamp#turn_0')
show('SL05/1', 'slope', 'small', 4.6, S + 'lamp#turnx0')
show('SL05/2', 'slope', 'small', 4.6, S + 'lamp#onep_0')
show('SL05/3', 'slope', 'small', 4.6, S + 'lamp#oned_0')
show('SL05/4', 'slope', 'small', 4.6, [S + f'lamp#both{k}_0' for k in ('00', '01', '10', '11')])
show('SL05/5', 'slope', 'small', 4.6, [S + f'lamp#{k}x0' for k in ('both00', 'both01', 'both10', 'both11', 'onep', 'oned')])
show('SL05/6', 'slope', 'small', 4.6, [S + 'lamp#slippx0', S + 'lamp#slipdx0'])
show('SL06/0', 'slope', 'small', 4.6, 't:slope/ring#0')
show('SL06/1', 'slope', 'small', 4.6, S + 'basin#feather_0')
show('SL06/2', 'slope', 'board', 4.6, S + 'basin#catch_0')
show('SL06/3', 'slope', 'board', 4.6, S + 'basin#catchx0')
show('SL06/4', 'slope', 'board', 4.6, S + 'basin#luck_0')
show('SL06/5', 'slope', 'board', 4.6, S + 'basin#luckx0')
show('SL06/6', 'slope', 'small', 4.6, 't:slope/ring_n#0')
show('SL07/0', 'slope', 'small', 5.1, ('t:slope/al_two#0', 0, 1.7), ('t:slope/al_two#3', 1.7, 5.1))
show('SL07/1', 'slope', 'small', 5.1, ('t:slope/al_d1#0', 0, 1.7), ('t:slope/al_d1#2', 1.7, 5.1))
show('SL07/2', 'slope', 'small', 5.1, ('t:slope/al_p1#0', 0, 1.7), ('t:slope/al_p1#2', 1.7, 5.1))
show('SL07/3', 'slope', 'small', 5.1, 't:slope/al_2#2')
show('SL07/4', 'slope', 'small', 5.1, 't:slope/al_2d#2')
show('SL07/5', 'slope', 'small', 5.1, 't:slope/al_2p#2')
show('SL08/0', 'slope', 'small', 4.4, 't:slope/hail#1')
show('SL09/0', 'slope', 'small', 4.7, 't:slope/pin#0')
show('SL09/1', 'slope', 'small', 4.7, S + 'post#shut_0')
show('SL09/2', 'slope', 'small', 4.7, S + 'post#cover_0')
show('SL09/3', 'slope', 'board', 4.7, S + 'post#pry_0')
show('SL09/4', 'slope', 'board', 4.7, S + 'post#pryx0')
show('SL09/5', 'slope', 'small', 4.7, S + 'post#pullx0')
show('SL09/6', 'slope', 'small', 4.7, 't:slope/pin3#0')
show('SL10/0', 'slope', 'center', 5.9, ['t:slope/seefire#0', 't:slope/seefire2#0'])
show('SL10/1', 'slope', 'board', 5.9, ['t:slope/seefire#2', 't:slope/seefire2#2'])
show('SL11/0', 'slope', 'small', 5.4, S + 'devil#sneak_0')
show('SL11/1', 'slope', 'board', 5.4, S + 'devil#sneakx0')
show('SL11/2', 'slope', 'board', 5.4, S + 'devil#trick_1')
show('SL11/3', 'slope', 'board', 5.4, S + 'devil#trickx0')
show('SL11/4', 'slope', 'board', 5.4, [S + 'devil#cock1_0', S + 'devil#cock2_0'])
show('SL11/5', 'slope', 'board', 5.4, S + 'devil#cock2x0')
show('SL11/6', 'slope', 'board', 5.4)
show('SL11/7', 'slope', 'board', 5.4)
show('SL12/0', 'slope', 'board', 5.1, S + 'braid#pin_0')
show('SL12/1', 'slope', 'board', 5.1, S + 'braid#eye_0')
show('SL12/2', 'slope', 'board', 5.1, S + 'braid#pinx0')
show('SL12/3', 'slope', 'board', 5.1, S + 'braid#eyex0')
show('SL12/5', 'slope', 'small', 5.1, ['t:slope/crowseen#0', 't:slope/crowseen2#0'])

# ------------------------------------------------------------------ the court
Y = D + 'y.'
# he is in the data from the first line on, but runs in with the second, stops, and gives the sabre with the third
show('CO01/w', 'court', 'small', .1, 't:court/open#0')
show('CO01/0', 'court', 'small', 4.2, ('t:court/open#1', 0, 2.2), ('t:court/open#2', 2.2, 4.2), ('t:court/open#3', 4.1, 4.2), slot='court.fedor')
show('CO02/0', 'court', 'small', 5.2, Y + 'cat#conf1_0')
show('CO02/1', 'court', 'small', 5.2, Y + 'cat#conf2_0')
show('CO03/0', 'court', 'focus', 5.6, O + 'y.bench#start/ok1#0')
show('CO03/1', 'court', 'focus', 5.6, O + 'y.bench#start/ok2#0')
show('CO03/2', 'court', 'focus', 5.6, O + 'y.bench#start/bad#0')
show('CO03/3', 'court', 'small', 5.6, O + 'y.gate#start/fix#0')
for n in (1, 2, 3, 4):
    t = f't:court/yavin{n}#'
    show(f'CO04/{n - 1}', 'court', 'focus', 10.9, (t + '0', .4, 1.98), (t + '1', 1.72, 3.02), (t + '3', 2.94, 4.24), (t + '4', 4.2, 9.35))
V = O + 'y.cat#vote/'
show('CO05/1', 'court', 'board', 4.8, V + 'yes#0')
show('CO05/2', 'court', 'board', 4.8, V + 'yes1#0')
show('CO05/3', 'court', 'board', 4.8, Y + 'cat#yes2_1')
show('CO05/4', 'court', 'board', 4.8, Y + 'cat#stop_0')
show('CO05/5', 'court', 'board', 4.8, O + 'y.cat#waver/go#0')
show('CO06/0', 'court', 'small', 5.9, Y + 'cat#go1_1')
show('CO06/1', 'court', 'small', 5.9, Y + 'cat#go3_1')
show('CO06/2', 'court', 'small', 5.9, Y + 'cat#go2_1')

# ------------------------------------------------------------------ the hill and the mill: their own names since D4
bind = json.loads((Path(__file__).with_name('witches_d4.json')).read_text('utf8'))
for ref, c in bind.items():
    put(ref, c['fx'], dict(c.get('params') or {}))
G = D + 'g.'
show('entrance', 'hill', 'center', 4.85, G + 'guard#start', act='entrance')
K = O + 'c8.knot#open/'
for n in (1, 2, 3, 4):
    show(f'look{n}_0', 'hill', 'focus', 3.4 if n == 4 else 3.2, G + f'pot#look{n}_0', act=f'look{n}_0')
show('knock', 'hill', 'focus', 4.7, O + 'g.pot#on/knock#0', act='knock')
show('knockEarly', 'hill', 'focus', 1.9, O + 'g.pot#on/early#0', act='knock', mute=True, whole=4.7)
show('jerk', 'hill', 'focus', 2.9, 't:hill/pulled1#0', act='jerk')
show('gold', 'hill', 'focus', 3.66, 't:hill/gold#0', act='HG')
show('wash', 'hill', 'focus', 3.23, O + 'g.pot#on/wash#0', act='HW')
for n in range(1, 6):
    show(f'six/trial{n}', 'hill', 'board', 4, G + f'w{n}#start')
show('six/breakTie', 'hill', 'focus', 4.2, O + 'g.yav#start/hey#0')
show('H01', 'hill', 'board', 1.32, [O + f'g.guard#start/{k}#1' for k in ('bluff1', 'bluff3')])
show('strike7a', 'hill', 'story', 5.2, 't:hill/done7#0', draw='hill', hold=0)
show('strike7b', 'hill', 'story', 3.8, 't:hill/done7#3', draw='hill', hold=0)
show('reveal', 'mill', 'center', 4.7, 't:mill/open#0', act='M00')
show('pay', 'mill', 'focus', 7.1, 't:mill/pay#4', act='M14')
show('ta', 'mill', 'focus', 4.2, [D + 'c8.knot#try_0', D + 'c8.knot#ta_0'], act='ta')
show('tb', 'mill', 'focus', 4.2, D + 'c8.knot#tb_0', act='tb')
show('release', 'mill', 'focus', 5, K + 'good#0', act='M23')
show('mother', 'mill', 'center', 5.25, O + 'm.mom#start/push#0', act='M21')
show('lid', 'mill', 'focus', 4.35, ('q:sp.q.wolf#0', 0, 2.2), ('q:sp.q.wolf#3', 1.75, 4.35), act='M22')
show('six/reflectA', 'mill', 'board', 4.5, 't:mill/open_a#2')
show('six/reflectB', 'mill', 'board', 4.5, 't:mill/open_b#2')
show('six/strain', 'mill', 'focus', 4.5, D + 'm.fed#step_0')
show('six/waterGlass', 'mill', 'focus', 5, D + 'c8.pool#show_0')
show('warn', 'mill', 'focus', 3.15, D + 'm.mom#warn_0', act='warn')
show('strand', 'mill', 'focus', 5, (K + 'ill#0', 0, 2.05), (K + 'ill#2', 1.95, 3.35), (K + 'ill#3', 3.1, 5), act='M24')
show('wheel', 'mill', 'story', 9, draw='mill', hold=0)
show('keysFirst', 'mill', 'focus', 3.6, draw='keys', slot='mill.keys.first')
show('keysDirect', 'mill', 'focus', 3.4, draw='keys', slot='mill.keys.direct')
show('keysVia', 'mill', 'focus', 5, draw='keys', slot='mill.keys.via')
show('keysDoor', 'mill', 'focus', 3.4, draw='keys', slot='mill.door')
# the keys: who gives them and who takes them, never a pair of hands that the line does not name
for ref, frm, to, phase, *via in (('t:mill/jam#6', 'pool', 'cat', 'given'), ('t:mill/e7#3', 'cat', '', 'door'), ('t:mill/e8#9', 'cat', 'fed', 'passed'),
                            ('t:mill/e9#8', 'cat', 'fed', 'passed', 'pool'), ('t:mill/e9#11', '', '', 'both')):
    PLACES[ref] = [c for c in PLACES.get(ref, []) if c['fx'] != 'mill.serve']
    put(ref, 'mill.serve', {'phase': phase, **({'from': frm} if frm else {}), **({'to': to} if to else {}), **({'via': via[0]} if via else {})})

# ------------------------------------------------------------------ the dawns
# where the last large picture of each line has fully come: there it waits. The very last one goes on into the accepted
# closing picture of the ending (the engine shows that at the end of a line, so no line but the last may run to its end)
HOLDS = {'fin1': [2.2, 2.6, 2.2, 2.3, 2.66], 'fin2': [2.2, 2.6, 2.2, 2.2], 'fin3': [2.2, 2.2, 2.65], 'fin4': [2.2, 2.6, 2.2, 2.2], 'fin5': [2.6, 2.6, 2.2, 2.2],
         'fin6a': [2.6, 2.2, 2.6, 2.2, 2.66, 2.66], 'fin6b': [2.2, 2.6, 2.2, 2.66], 'fin7': [2.6, 2.2, 2.6], 'fin8': [2.2, 2.3, 2.2, 2.3], 'fin9': [2.2, 2.3, 2.6, 2.2],
         'fin10': [2.2, 2.6, 2.2, 2.6, 2.2, 2.2], 'missing': [5.1]}
LINES = {'fin1': ('dawn', 5), 'fin2': ('late', 4), 'fin3': ('late', 3), 'fin4': ('late', 4), 'fin5': ('after', 4), 'fin6a': ('dawn', 6),
         'fin6b': ('dawn', 4), 'fin7': ('late', 3), 'fin8': ('late', 4), 'fin9': ('late', 4), 'fin10': ('after', 6)}
for sid, (scene, n) in LINES.items():
    show(sid, 'dawn', 'ending', 2.7 * n, lines=n, holds=HOLDS[sid])
    for i in range(n):
        put(f't:{scene}/e_{sid}#{i}', 'sp.dawn', {'show': sid, 'line': i})
show('missing', 'dawn', 'ending', 5.9, lines=1, holds=HOLDS['missing'])
put('t:dawn/missing#0', 'sp.dawn', {'show': 'missing', 'line': 0})

# ------------------------------------------------------------------ the open facts the pictures need: flags already told to the table
FACTS = {'fair': {'down': 'downbarrel', 'gate': 'serko'}, 'house': {'boot': 'o_fed', 'flew': 'flew'},
         'below': {'cracked': 'cracked', 'potout': 'potout', 'boxjam': 'boxjam', 'modelwon': 'modelwon'},
         'slope': {'pinp': 'pinp', 'pind': 'pind', 'oldout': 'oldout', 'spare': 'spare', 'roostout': 'roostout', 'ringing': 'ringing', 'rang': 'rang', 'slipped': 'slipped', 'muted': 'muted', 'devhid': 'devhid', 'braidout': 'braidout'},
         'court': {'freed': 'handfree'}}


def wooden(refs):
    """The talk of the wooden house: which slots are filled is the name of the node, z s d c = bolt, shutter, dog, candle."""
    for r in refs:
        if not r.startswith(B + 'model#p'):
            continue
        name = r.split('#')[1]
        order = name[1:].split('_')[0]
        if name.endswith('_go_0'):
            put(r, 'sp.show', {'show': 'BE07/0' if order == 'zsd' else 'BE08/0', 'order': order})
        elif '_' not in name:
            put(r, 'sp.show', {'show': 'BE06/0', 'order': order} if order else {'show': 'BE05/0'})


def main():
    keys = Path(__file__).with_name('witches_lines.txt').read_text('utf8').split()
    wooden(keys)
    lost = [r for r in PLACES if r not in keys]
    if lost:
        raise SystemExit('no such lines: ' + ', '.join(lost))
    cues = {}
    for ref in sorted(PLACES):
        cues[ref] = [{'id': f'b5.{i}', **c} for i, c in enumerate(PLACES[ref])]
    looks = json.loads((CAMPAIGN / 'looks.json').read_text('utf8'))
    for sid, facts in FACTS.items():
        looks['scenes'][sid]['looks'] += [{'id': k, 'when': {'all': [f], 'none': []}} for k, f in facts.items()]
    geo = {k: {'geometry': v['geometry']} for k, v in looks['scenes'].items()}
    files = {CLIENT: SHOWS, STAGE / 'stage.json': {'schema': 'tablebound.stage/1', 'campaign': 'witches_spoon', 'cues': cues, 'scenes': geo}, STAGE / 'looks.json': looks}
    for p, x in files.items():
        s = json.dumps(x, ensure_ascii=False, indent=1) + '\n'
        if '--check' in sys.argv:
            if not p.is_file() or p.read_text('utf8') != s:
                raise SystemExit(f'{p.relative_to(ROOT)} is not what the table says')
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(s, 'utf8', newline='\n')
    print(len(SHOWS), 'shows,', len(cues), 'lines,', sum(map(len, cues.values())), 'signals')


if __name__ == '__main__':
    main()
