"""Audited classroom models and bounded numerical checks for the scene language."""

import itertools
import math
import operator
import re
from copy import deepcopy

import lesson_flow

GUIDES = {
    "methane": "观察四根等长的碳氢键在三维空间的分布，比较最小夹角",
    "evidence": "标记两个顶点，比较两种构型中选择的位置关系",
    "collision": "观察一维碰撞前后速度和总动量",
    "slope": "在抛物线上移动第二点，观察割线斜率趋近切线斜率",
}


def supported(kind, question):
    if kind not in GUIDES:
        return False
    if kind == "methane" and re.search(
        "乙烷|氨气|水分子|二氧化碳|甲醇|甲醛|金刚石|轨道云|电子云图|反应过程", question
    ):
        return False
    if kind == "slope" and re.search(
        r"sin|cos|ln|log|[三立]次|分段|绝对值|[=＝]|[xX][³⁴^]|自定义|椭圆|圆的切线|双曲线|正弦|余弦",
        question,
    ):
        return False
    if kind == "collision" and re.search(
        r"(?<![一维])\d+(?:\.\d+)?\s*(?:kg|米|m/|千克|克|秒|牛)|[=＝]|二维|斜碰|斜坡|摩擦|多球|三个|三球|粘在一起|迎面|相向|追及|三维|2D|3D",
        question,
        re.I,
    ):
        return False
    if kind == "evidence" and not re.search(r"二氯甲烷|两处取代|取代位置", question):
        return False
    return True


def request_kind(text):
    kind = lesson_flow.topic(text, "")
    return kind if supported(kind, text) else ""


def methane(mark=False):
    # Directions (±1, ±1, ±1) with alternating z, normalized after flattening.
    controls = [
        dict(
            id="model",
            label="空间排列",
            min=0,
            max=1,
            step=1,
            value=0,
            options=["正四面体", "平面假设"],
        )
    ]
    pairs = list(itertools.combinations(range(4), 2))
    controls.append(
        dict(
            id="pair",
            label="标记顶点" if mark else "选择两根键",
            min=0,
            max=5,
            step=1,
            value=0,
            options=[f"{i + 1} 与 {j + 1}" for i, j in pairs],
        )
    )
    shapes = [dict(kind="ball", points=[[0, 0, 0]], radius=0.48, color="ink", text="C")]
    s = "2.2/sqrt(2+(1-model)^2)"
    points = []
    for i, (x, y, z) in enumerate([(1, 1, 1), (-1, 1, -1), (-1, -1, 1), (1, -1, -1)]):
        pt = [f"{x}*{s}", f"{y}*{s}", f"{z}*(1-model)*{s}"]
        points.append(pt)
        # Each integer option selects exactly two vertices, including opposite pairs on the plane.
        selected = "+".join(f"max(0,1-abs(pair-{k}))" for k, pair in enumerate(pairs) if i in pair)
        shapes.append(dict(kind="line", points=[[0, 0, 0], pt], color="gray", width=6))
        if not mark:
            shapes.append(
                dict(kind="line", points=[[0, 0, 0], pt], color="gold", width=6, visible=selected)
            )
        ball = dict(kind="ball", points=[pt], radius=0.37, text=str(i + 1) if mark else f"H{i + 1}")
        shapes.append(dict(**ball, color="gold", visible=selected))
        shapes.append(dict(**ball, color="blue", visible=f"1-({selected})"))
    for i, j in itertools.combinations(range(4), 2):
        shapes.append(
            dict(
                kind="line",
                points=[points[i], points[j]],
                dashed=True,
                width=1,
                opacity=0.44,
                color="green",
                visible="1-model",
            )
        )
    readings = [
        # In the flat comparison only pairs 1-3 and 2-4 are opposite.
        dict(
            label="所选夹角",
            value="(1-model)*acos(-1/3)*180/pi+model*90*(1+max(0,1-abs(pair-1))+max(0,1-abs(pair-4)))",
            unit="°",
        ),
        dict(label="最小键角", value="acos(-(1-model)^2/(2+(1-model)^2))*180/pi", unit="°"),
        dict(label="最大键角", value="acos((-2+(1-model)^2)/(2+(1-model)^2))*180/pi", unit="°"),
    ]
    return dict(
        title="两处取代的位置对照" if mark else "甲烷的空间结构",
        guide="切换排列，再选择两个顶点，观察金色标记之间的距离。"
        if mark
        else "拖动旋转甲烷，切换到平面假设，比较四根键中最小的夹角。",
        note="金色仅标记两处取代位置，忽略取代后的键长和键角变化。"
        if mark
        else "金色标出所选的两根键，虚线是辅助线。平面排列仅用于对照。",
        lab="evidence" if mark else "methane",
        dimension=3,
        span=5.9,
        controls=controls,
        readings=readings,
        shapes=shapes,
    )


def collision():
    # Unit incident velocity, target B initially at rest, no external impulse.
    va = "(m-e)/(m+1)"
    vb = "m*(1+e)/(m+1)"
    impact = "min(1,floor(t/3))"
    return dict(
        title="一维碰撞与动量",
        lab="collision",
        span=9,
        duration=5,
        guide="改变质量或恢复系数，预览碰撞后的状态。再从头播放，比较碰撞前后的总动量。",
        note="向右为正。A 初速 1 m/s，B 初速为零、质量 1 kg。忽略外力冲量，按瞬时碰撞计算。暂停时调参会预览碰后状态。",
        controls=[
            dict(id="m", label="A 的质量 (kg)", min=0.5, max=3, step=0.5, value=1),
            dict(id="e", label="恢复系数", min=0, max=1, step=0.05, value=1),
        ],
        shapes=[
            dict(kind="line", points=[[-4, -0.43], [4, -0.43]], color="gray"),
            dict(
                kind="ball",
                points=[[f"-.43+min(t-3,0)+max(t-3,0)*{va}", 0]],
                text="A",
                color="blue",
                radius=0.43,
            ),
            dict(
                kind="ball",
                points=[[f".43+max(t-3,0)*{vb}", 0]],
                text="B",
                color="gold",
                radius=0.43,
            ),
        ],
        readings=[
            dict(label="A 速度", value=f"1+{impact}*({va}-1)", unit=" m/s"),
            dict(label="B 速度", value=f"{impact}*{vb}", unit=" m/s"),
            dict(label="总动量", value=f"m+{impact}*(m*({va}-1)+{vb})", unit=" kg·m/s"),
            dict(label="总动能", value=f"(m+{impact}*(m*(({va})^2-1)+({vb})^2))/2", unit=" J"),
        ],
    )


def build(kind, presets, conceal=False):
    if kind == "collision":
        scene = collision()
    elif kind == "slope":
        scene = deepcopy(presets["derivative"])
        scene["lab"] = "slope"
    else:
        scene = methane(kind == "evidence")
    if conceal:
        scene["conceal"] = True
        scene["guide"] = {
            "slope": "按播放，观察 Q 靠近 P 时两条线的位置变化。",
            "collision": "按播放，观察碰撞前后两球各自向哪个方向运动。",
            "methane": "切换两种排列，观察哪一种能让四个方向分得更开。",
            "evidence": "切换排列，再选择两个顶点，观察金色标记之间的距离。",
        }[kind]
    return scene


OPS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": operator.truediv,
    "^": math.pow,
    "%": math.fmod,
    "min": min,
    "max": max,
    "abs": abs,
    **{k: getattr(math, k) for k in "sin cos tan sqrt exp log acos asin atan2 floor ceil".split()},
}


def calc(expr, env):
    if isinstance(expr, str):
        return env[expr]
    if not isinstance(expr, list):
        return expr
    result = OPS[expr[0]](*(calc(x, env) for x in expr[1:]))
    if not math.isfinite(result) or abs(result) > 1e12:
        raise ValueError("公式计算超出显示范围")
    return result


def sample(scene, values, p):
    v = dict(values, p=p, t=p * scene["duration"], pi=math.pi)
    shapes = []
    for i, o in enumerate(scene["shapes"]):
        if not o["opacity"] or calc(o["visible"], v) <= 0:
            continue
        radius = calc(o["radius"], v) if o["kind"] in ("point", "ball", "ring") else 0
        if radius < 0:
            raise ValueError("半径不能为负数")
        if o["kind"] in ("point", "ball", "ring") and radius == 0 and not o["text"]:
            continue
        is_curve = o["kind"] == "curve"
        if is_curve:
            start, end = calc(o["start"], v), calc(o["end"], v)
        for u in [start, (start + end) / 2, end] if is_curve else [0]:
            v["u"] = u
            pts = tuple(
                tuple(round(calc(x, v), 7) for x in pt[: scene["dimension"]]) for pt in o["points"]
            )
            shapes.append((i, pts, round(radius, 7)))
    return (tuple(shapes), tuple(round(calc(r["value"], v), 3) for r in scene["readings"]))


def check_lab(scene, values, p, frame):
    kind = scene.get("lab")
    shapes, readings = frame
    if kind in ("methane", "evidence"):
        balls = [
            (pts[0], scene["shapes"][i]["color"])
            for i, pts, _ in shapes
            if scene["shapes"][i]["kind"] == "ball"
        ]
        pts = [pt for pt, _ in balls if any(pt)]
        if (
            len(balls) != 5
            or len(pts) != 4
            or any(abs(math.dist(pt, [0, 0, 0]) - 2.2) > 1e-5 for pt in pts)
        ):
            raise ValueError("甲烷的中心或键长异常")
        angles = sorted(
            math.degrees(
                math.acos(
                    sum(x * y for x, y in zip(a, b, strict=True))
                    / (math.hypot(*a) * math.hypot(*b))
                )
            )
            for a, b in itertools.combinations(pts, 2)
        )
        expected = (
            [90] * 4 + [180] * 2 if values["model"] else [math.degrees(math.acos(-1 / 3))] * 6
        )
        if max(abs(a - b) for a, b in zip(angles, expected, strict=True)) > 0.001 or readings[
            1:
        ] != (
            round(angles[0], 3),
            round(angles[-1], 3),
        ):
            raise ValueError("键角与构型不一致")
        marked = [pt for pt, c in balls if c == "gold"]
        if len(marked) != 2 or not math.isclose(
            math.dist(*marked), 4.4 * math.sin(math.radians(readings[0] / 2)), abs_tol=0.0001
        ):
            raise ValueError("所选顶点与键角读数不一致")
    if kind == "collision":
        a, b, total, energy = readings
        m = values["m"]
        if (
            abs(m * a + b - m) > 0.003
            or abs(total - m) > 0.001
            or abs(energy - (m * a * a + b * b) / 2) > 0.005
            or p >= 0.6
            and abs(b - a - values["e"]) > 0.002
        ):
            raise ValueError("碰撞速度或守恒关系有误")
    if kind == "slope":
        a, h = values["a"], values["b"] * (1 - 0.99 * p)
        if abs(readings[0] - ((a + h) ** 2 - a**2) / h) > 0.001 or abs(readings[1] - 2 * a) > 0.001:
            raise ValueError("割线或切线的斜率有误")


def uses_time(scene):
    """Inspect only formulas used by the renderer, not captions or dormant fields."""

    def timed(expr):
        if isinstance(expr, list):
            return any(timed(x) for x in expr)
        return expr in ("t", "p")

    for shape in scene["shapes"]:
        if not shape["opacity"]:
            continue
        if timed(shape["visible"]) or any(
            timed(pt[: scene["dimension"]]) for pt in shape["points"]
        ):
            return True
        if shape["kind"] in ("point", "ball", "ring") and timed(shape["radius"]):
            return True
        if shape["kind"] == "curve" and (timed(shape["start"]) or timed(shape["end"])):
            return True
    return False


def verify(scene):
    """Run only on new scenes. Old conversations must remain readable."""
    base = {k["id"]: k["value"] for k in scene["controls"]}

    radius = 0.0

    def sweep(values):
        nonlocal radius
        frames = []
        for p in (0, 0.5, 1):
            frame = sample(scene, values, p)
            check_lab(scene, values, p, frame)
            if scene["dimension"] == 3 and not scene.get("lab") and not scene["axes"]:
                for _, points, r in frame[0]:
                    radius = max(radius, max(math.hypot(*pt) + r for pt in points))
            frames.append(frame)
        if not frames[0][0]:
            raise ValueError("画面中没有可见对象")
        return tuple(frames)

    try:
        initial = sweep(base)
        if (uses_time(scene) or re.search("播放|进度条|暂停", scene["guide"])) and len(
            {f[0] for f in initial}
        ) < 2:
            # Sample more than the common zero crossings of periodic curves.
            if all(sample(scene, base, p)[0] == initial[0][0] for p in (0.125, 0.37, 0.79)):
                raise ValueError("播放时改变时间未改变图形")
        for control in scene["controls"]:
            a, b = control["min"], control["max"]
            step = control["step"]
            samples = (
                range(len(control["options"]))
                if control.get("options")
                else {a, b, a + step, a + int((b - a) / 2 / step) * step}
            )
            results = {sweep({**base, control["id"]: value}) for value in samples}
            if control.get("options") and len(results) < len(samples):
                raise ValueError(f"参数 {control['id']} 含有显示效果完全相同的选项")
            if len(results | {initial}) < 2:
                raise ValueError(f"参数 {control['id']} 未改变任何图形或读数")
        if scene.get("lab") in ("methane", "evidence"):
            for i, j in itertools.product(range(2), range(6)):
                sweep(dict(model=i, pair=j))
        # Use one stable scale across camera rotation, time and parameter changes.
        if radius and (radius * 2 < scene["span"] * 0.55 or radius * 2 > scene["span"] * 0.96):
            if radius * 2.3 > 10000:
                raise ValueError("三维图形超出可显示范围")
            return max(0.1, round(radius * 2.3, 6))
        return scene["span"]
    except (ArithmeticError, TypeError, KeyError) as exc:
        raise ValueError("请检查公式在起点、中点、终点及参数边界的定义域") from exc
