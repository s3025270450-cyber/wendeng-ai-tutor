"""Original notes, separate from real teacher uploads."""

from datetime import date, timedelta


def sample(key, offset, title, subject, theme, topics, prompts, notes):
    day = (date.today() - timedelta(days=offset)).isoformat()
    return {
        "course": dict(
            id=key,
            day=day,
            title=title,
            subject=subject,
            theme=theme,
            topics=topics,
            prompts="\n".join(prompts),
        ),
        "source": dict(title=title + " · 课堂笔记", content=notes.strip()),
    }


EXAMPLES = [
    sample(
        "methane",
        0,
        "甲烷的结构与性质",
        "化学",
        "chem",
        "空间结构|二氯甲烷|取代反应|键角",
        [
            "为什么甲烷是正四面体？",
            "二氯甲烷只有一种，能说明什么？",
            "取代反应为什么需要光照？",
        ],
        """
01  甲烷的空间结构

甲烷的分子式为 CH₄。碳原子位于正四面体中心，四个氢原子位于四个顶点。四根碳氢键等价，相邻两根键的夹角约为 109°28′。纸面上的十字形结构式只表示连接方式。

02  二氯甲烷与构型推理

若假定四个氢位于平面正方形的顶点，两处取代有相邻和相对两类位置。正四面体上，任意两个顶点都共用一条棱，任取一对均等价。观察到二氯甲烷只有一种结构，可以在上述候选中排除平面正方形。推理的适用范围要与候选模型对应。

03  甲烷的取代反应

甲烷在光照下与氯气反应。光能使部分氯分子中的氯氯键发生均裂，引发链反应。第一步净反应式为 CH₄ + Cl₂ → CH₃Cl + HCl。进一步取代可产生其他氯代物。
""",
    ),
    sample(
        "derivative",
        1,
        "导数的几何意义",
        "数学",
        "math",
        "切线|割线|变化率",
        ["割线是怎么变成切线的？", "导数为零就是极值点吗？"],
        """
01  平均变化率

函数 y = f(x) 在 x₀ 和 x₀ + h 两点之间的平均变化率为 [f(x₀ + h) − f(x₀)] / h，其中 h 不为 0。它在图像上对应两点连成的割线的斜率。

02  瞬时变化率

若 h 趋向 0 时割线斜率存在有限极限，这个极限就是 f′(x₀)，也就是曲线在该点的切线斜率。导数为零并不足以保证有极值，例如 y = x³ 在原点处。
""",
    ),
    sample(
        "momentum",
        2,
        "动量守恒定律",
        "物理",
        "physics",
        "动量|冲量|碰撞",
        ["两辆小车碰撞后，动量为什么守恒？", "动量守恒时动能也守恒吗？"],
        """
01  系统与外力

在选定时间段内，系统总动量的变化等于合外力的冲量。如果系统所受合外力为零或外力合冲量为零，初末总动量相同。

02  碰撞问题

两辆小车的相互作用力大小相等、方向相反，内力冲量相互抵消。沿轨道方向外力冲量可以忽略时，总动量近似守恒。碰撞中一部分动能可能转化为内能等，因此还要区分弹性碰撞与非弹性碰撞。
""",
    ),
]
