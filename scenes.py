"""A bounded scene language. Only numeric expression trees reach the player."""

import ast
import json
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

import diagnostics
import llm
import science
from pedagogy import POLICY
from storage import ROOT

OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "^", ast.Mod: "%"}
FUNCS = {
    "sin": 1,
    "cos": 1,
    "tan": 1,
    "abs": 1,
    "sqrt": 1,
    "exp": 1,
    "log": 1,
    "acos": 1,
    "asin": 1,
    "atan2": 2,
    "min": 2,
    "max": 2,
    "floor": 1,
    "ceil": 1,
}
NAMES = {"t", "p", "pi", "u", *FUNCS}
Num = float | str


def expression(value, names):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if abs(value) <= 1e7 and math.isfinite(value):
            return value
        raise ValueError("超出数值范围")
    if not isinstance(value, str) or len(value) > 180:
        raise ValueError("需要短公式")
    try:
        root = ast.parse(value.strip().replace("^", "**").replace("π", "pi"), mode="eval")
    except (SyntaxError, ValueError, RecursionError):
        raise ValueError("公式语法有误") from None
    if sum(1 for _ in ast.walk(root)) > 110:
        raise ValueError("公式过长")

    def tree(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return expression(node.value, names)
        if isinstance(node, ast.Name) and node.id in names:
            return node.id
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return ["*", -1 if isinstance(node.op, ast.USub) else 1, tree(node.operand)]
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            return [OPS[type(node.op)], tree(node.left), tree(node.right)]
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and not node.keywords
            and FUNCS.get(node.func.id) == len(node.args)
        ):
            return [node.func.id, *(tree(a) for a in node.args)]
        raise ValueError("公式只能使用已定义的变量和数学函数")

    return tree(root.body)


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Knob(Spec):
    options: list[str] | None = Field(default=None, min_length=2, max_length=8)
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,11}$")
    label: str = Field(min_length=1, max_length=24)
    min: float = Field(ge=-1e5, le=1e5)
    max: float = Field(ge=-1e5, le=1e5)
    value: float
    step: float = Field(default=0.01, ge=0.0001, le=1e5)


class Reading(Spec):
    label: str = Field(min_length=1, max_length=26)
    value: Num
    unit: str = Field(default="", max_length=10)


class Shape(Spec):
    kind: Literal["ball", "point", "label", "line", "arrow", "polygon", "curve", "ring"]
    points: list[list[Num]] = Field(min_length=1, max_length=48)
    color: str = Field(
        default="green", pattern=r"^(green|blue|gold|red|ink|violet|gray|white|#[a-fA-F0-9]{6})$"
    )
    text: str = Field(default="", max_length=42)
    radius: Num = 0.16
    width: float = Field(default=2.5, ge=0.2, le=28)
    opacity: float = Field(default=1, ge=0, le=1)
    dashed: bool = False
    start: Num = 0.0
    end: Num = 1.0
    visible: Num = 1.0


class Scene(Spec):
    lab: Literal["methane", "evidence", "slope", "collision"] | None = None
    conceal: bool = False
    title: str = Field(min_length=1, max_length=50)
    guide: str = Field(min_length=1, max_length=200)
    note: str = Field(default="教学示意，使用前请核对前提与数值。", max_length=160)
    dimension: Literal[2, 3] = 2
    duration: float = Field(default=8, ge=1, le=90)
    span: float = Field(default=10, ge=0.1, le=10000)
    axes: bool = False
    controls: list[Knob] = Field(default_factory=list, max_length=6)
    readings: list[Reading] = Field(default_factory=list, max_length=6)
    shapes: list[Shape] = Field(min_length=1, max_length=100)


def compile_scene(raw):
    scene = Scene.model_validate(raw)
    names = {"t", "p", "pi"}
    for k in scene.controls:
        if k.id in NAMES | names or not k.min <= k.value <= k.max or k.min + k.step > k.max + 1e-9:
            raise ValueError("滑块变量或范围有误")
        if k.options and (
            k.step != 1
            or k.min != 0
            or k.max != len(k.options) - 1
            or not k.value.is_integer()
            or any(not label or len(label) > 18 for label in k.options)
        ):
            raise ValueError("选项与参数范围不一致")
        names.add(k.id)
    data = scene.model_dump()
    for reading in data["readings"]:
        reading["value"] = expression(reading["value"], names)
    cost = 0
    for item in data["shapes"]:
        kind = item["kind"]
        points = item["points"]
        if kind in ("ball", "point", "label", "curve", "ring") and len(points) != 1:
            raise ValueError("单点图元需要一个坐标")
        if (kind in ("line", "arrow") and len(points) < 2) or (
            kind == "polygon" and len(points) < 3
        ):
            raise ValueError("缺少顶点")
        if kind == "label" and not item["text"]:
            raise ValueError("缺少标注")
        for field in ("radius", "start", "end", "visible"):
            item[field] = expression(item[field], names)
        for i, pt in enumerate(points):
            if len(pt) not in (2, 3):
                raise ValueError("坐标必须为二维或三维")
            scope = names | {"u"} if kind == "curve" else names
            points[i] = [expression(x, scope) for x in pt]
        cost += len(json.dumps(points)) * (160 if kind == "curve" else 1)
    if cost > 700000:
        raise ValueError("图元过于复杂")
    return data


def capabilities(raw):
    scene = compile_scene(raw)
    result = ["缩放", "复位", "全屏"]
    if scene["dimension"] == 3:
        result.append("拖动旋转")

    if science.uses_time(scene):
        result.append("播放和拖动时间轴")
    if scene["readings"]:
        result.append("点击眼睛显示或隐藏读数")
    return result


def laboratory(kind, conceal=False):
    if kind not in science.GUIDES:
        raise ValueError("未知学科模型")
    raw = science.build(kind, PRESETS, conceal)
    science.verify(compile_scene(raw))
    return raw


def encode(raw):
    # Store the compact source so the next edit can reuse it without reverse engineering.
    compile_scene(raw)
    return json.dumps(raw, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


SCENE_PROMPT = POLICY["scene"]
PRESETS = json.loads((ROOT / "teaching/examples/scenes.json").read_text(encoding="utf-8"))


class SceneUnavailable(llm.ModelError):
    """An unsupported or invalid scene still allows a text response."""


async def generate(request, context, key, model, previous=None):
    data = dict(request=request, context=context, previous=previous)
    messages = [
        {"role": "system", "content": SCENE_PROMPT},
        {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
    ]
    for attempt in range(2):
        content = "".join([v async for v in llm.complete(messages, key, model, "scene")])
        try:
            if len(content) > 48000:
                raise ValueError("请缩短输出")
            raw = json.loads(content)
            if (
                isinstance(raw, dict)
                and isinstance(raw.get("clarify"), str)
                and raw["clarify"].strip()
            ):
                raise SceneUnavailable(raw["clarify"].strip()[:170])
            if not isinstance(raw, dict) or "lab" in raw or "conceal" in raw:
                raise ValueError("专用实验标记仅由学科模块设置")
            if science.request_kind(str(raw.get("title", ""))) == "methane":
                raise ValueError("甲烷空间结构应由专用几何模块计算")
            compiled = compile_scene(raw)
            span = science.verify(compiled)
            if span != compiled["span"]:
                raw["span"] = span
                diagnostics.update(auto_fit=True)
            encode(raw)
            return raw
        except (ValueError, TypeError, RecursionError, OverflowError) as exc:
            if isinstance(exc, ValidationError):
                detail = str([(e["loc"], e["type"]) for e in exc.errors()[:4]])[:240]
            else:
                detail = str(exc)[:125]
            diagnostics.update(scene_retry=True)
            if attempt == 0:
                messages += [
                    {"role": "assistant", "content": content[:11000] or "{}"},
                    {"role": "user", "content": "请修复后重新生成完整 JSON。校验提示 " + detail},
                ]
    raise SceneUnavailable("这次演示没有通过格式校验。请简化要展示的过程，或改用内置示例。")


def match_preset(question, lesson=""):
    words = {
        "waves": ["波", "振幅"],
        "geometry": ["正方体", "立方体", "截面"],
        "momentum": ["碰撞", "动量"],
        "orbit": ["地球", "月球", "公转"],
        "derivative": ["割线", "切线", "导数"],
        "methane": ["甲烷", "四面体", "CH4", "CH₄"],
    }
    for key, keywords in words.items():
        if any(k in question for k in keywords):
            return key
    if len(question) <= 22 and not any(
        k in question for k in ["星", "运动", "函数", "轨迹", "历史", "诗", "摆", "分子", "圆"]
    ):
        return next((key for key, ks in words.items() if any(k in lesson for k in ks)), None)
    return None
