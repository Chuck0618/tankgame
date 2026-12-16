# chuck-genesis v19 -- 自研架构底盘: 威胁回避导航 + 机会主义开火 + 排位意识
# 情报来源: 引擎实测(判定盒/弹速340/CD0.55/墙伤5/s/击退0.12s), 阿满与GLM公开策略的机制级逆向,
# 以及本方16轮A/B定论: 不追猎、不降门槛放水、不抢交火、不猎领跑者; 存活是入场券, (kills,hp)元组决定奖金.
import math

SQ = 0.7071
MV = (("STAY", 0.0, 0.0), ("N", 0.0, -1.0), ("NE", SQ, -SQ), ("E", 1.0, 0.0),
      ("SE", SQ, SQ), ("S", 0.0, 1.0), ("SW", -SQ, SQ), ("W", -1.0, 0.0), ("NW", -SQ, -SQ))
M = {"f": -1, "dt": 0.025, "spd": 125.0, "bs": 340.0, "prev": {}, "gv": {},
     "dry": {}, "last_fire": {}, "move": "STAY", "act": None, "hp": {}}


def _los(x1, y1, x2, y2, walls):
    # 线段-矩形 slab 裁剪: 与任一墙内部相交则视线受阻
    dx, dy = x2 - x1, y2 - y1
    for w in walls:
        wx, wy, ww, wh = w["x"], w["y"], w["w"], w["h"]
        t0, t1 = 0.0, 1.0
        for p, q in ((-dx, x1 - wx), (dx, wx + ww - x1), (-dy, y1 - wy), (dy, wy + wh - y1)):
            if p < 1e-9:
                if q < 0.0:
                    t0, t1 = 1.0, 0.0
                    break
            else:
                r = q / p
                if p < 0.0:
                    if r > t1:
                        t0, t1 = 1.0, 0.0
                        break
                    if r > t0:
                        t0 = r
                else:
                    if r < t0:
                        t0, t1 = 1.0, 0.0
                        break
                    if r < t1:
                        t1 = r
        if t0 < t1 - 1e-9:
            return False
    return True


def _fits(x, y, walls, mw, mh, pad=16.0):
    if x < pad or y < pad or x > mw - pad or y > mh - pad:
        return False
    for w in walls:
        if w["x"] - pad < x < w["x"] + w["w"] + pad and w["y"] - pad < y < w["y"] + w["h"] + pad:
            return False
    return True
