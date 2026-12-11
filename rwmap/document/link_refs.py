"""节点图连线的稳定编号绑定与改名迁移（纯数据层，不依赖 Qt）。

节点图没有独立的边表：每条边都是从对象的「引用属性」反推出来的
（见 ``widgets/trigger_graph_dock.py`` 的 ``EDGE_SPECS`` / ``collect_graph``）。
历史上这些引用可能写成触发器名字，于是对象一改名，引用就成了悬空串，所有
连线一起消失；而 Tiled ``object_id`` 与自定义 ``id`` 都可能重复，重名对象
按名字解析时永远命中第一个，连线连错目标。

本模块把「编号」定为每个触发器自己的自定义 ``id``（铁锈战争游戏侧也是用它
解析 alsoActivate / activatedBy），提供两件事：

1. :func:`stable_ref` / :func:`ensure_unique_trigger_id`：连线时保证两端拿到
   全图唯一的自定义 id，引用写编号而不是名字；
2. :func:`rewrite_refs_on_rename`：改名后把仍指向旧名字的引用迁移到该对象的
   唯一编号（波次链这类按名字编译的属性迁移到新名字）。

旧地图里手写的名字引用在解析端继续支持，迁移只在「用户确实改了名字」时发生。
"""
from __future__ import annotations

from .layer import ObjectLayer
from .map_document import allocate_trigger_id, used_trigger_ids
from .properties import WAVE_DISPATCH_WAVE_PROPERTY, WAVE_NEXT_PROPERTY

# 与 trigger_graph_dock.EDGE_SPECS 的键一一对应（测试里有断言守卫）。
LINK_PROPS = (
    "alsoActivate",
    "whenActivatedIds",
    "whenActivatedlds",
    "activatedBy",
    "deactivatedBy",
    "alsoDeactivate",
    "whenDeactivatedIds",
    "requiredFor",
    "next",
    WAVE_NEXT_PROPERTY,
    "rwmap_wave_link",
    "rwmap_wave_table_next",
    "nextUnit",
    "parentTrigger",
)

# 只有「调度器指向哪一波」存的是给游戏读的波次名字，改名要跟着改；
# 其余属性（含 rwmap_wave_next：wave_gen 的 _resolve 支持按编号解析）统一
# 迁到目标唯一编号，这样所有连线都真正绑定编号。
NAME_BASED_PROPS = frozenset({WAVE_DISPATCH_WAVE_PROPERTY})


def all_objects(doc):
    """文档里所有对象层的所有对象。"""
    for layer in getattr(doc, "layers", []) or []:
        if isinstance(layer, ObjectLayer):
            for obj in layer.objects:
                yield layer, obj


def split_refs(raw) -> list[str]:
    """按括号外的逗号 / 分号 / 空白切分，保留 token 原文（含生成参数）。"""
    out: list[str] = []
    depth = 0
    buf: list[str] = []
    for ch in str(raw or ""):
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth -= 1
            buf.append(ch)
        elif depth == 0 and ch in ",;\t\n\r ":
            tok = "".join(buf).strip()
            if tok:
                out.append(tok)
            buf = []
        else:
            buf.append(ch)
    tok = "".join(buf).strip()
    if tok:
        out.append(tok)
    return out


def ref_name(token: str) -> str:
    """取 token 的引用部分，丢掉 ``name(spawnChance=...)`` 里的参数。"""
    return str(token).split("(", 1)[0].strip()


def ensure_unique_trigger_id(doc, obj, used: set[str] | None = None) -> str:
    """返回 obj 的全图唯一自定义 id；缺失或与他人重复时重新分配。

    修正重复 id 是必要的：``collect_graph`` 的 ``by_tid.setdefault`` 在重名时
    永远命中第一个对象，连线会连到错的那一个。已有且唯一的 id 原样保留，
    以免破坏旧地图里其它引用。
    """
    props = obj.properties
    cur = str(props.get("id") or "").strip() if props is not None else ""
    if used is None:
        used = used_trigger_ids(doc)
    clash = cur and any(
        other is not obj
        and str(other.properties.get("id") or "").strip() == cur
        for _layer, other in all_objects(doc)
    )
    if cur and not clash:
        return cur
    # cur 为空或与他人重复：留在 used 里，allocate_trigger_id 不会再撞上来。
    new = allocate_trigger_id(obj, used)
    if props is not None:
        props.set("id", new, "string")
    return new


def stable_ref(doc, obj) -> str:
    """连线里引用 obj 用的稳定编号：优先自定义 id，兜底 Tiled object_id。"""
    tid = ensure_unique_trigger_id(doc, obj)
    if tid:
        return tid
    return str(getattr(obj, "object_id", "") or "")


def _name_aliases(obj) -> set[str]:
    """会因为改名而失效的引用串（小写）：名字与标签，不含编号。"""
    props = obj.properties
    raw = {
        getattr(obj, "name", ""),
        getattr(obj, "label", ""),
        props.get("name") if props is not None else "",
        props.get("label") if props is not None else "",
    }
    return {str(v).strip().lower() for v in raw if str(v or "").strip()}


def _aliases(obj) -> set[str]:
    """所有能引用到该对象的串（小写），用于判断旧名字是否已被别人占用。"""
    props = obj.properties
    extra = {
        props.get("id") if props is not None else "",
        str(getattr(obj, "object_id", "") or ""),
    }
    return _name_aliases(obj) | {
        str(v).strip().lower() for v in extra if str(v or "").strip()
    }


def rewrite_refs_on_rename(doc, records) -> int:
    """改名后把指向旧名字的引用迁移到稳定编号，返回被改的属性条数。

    ``records`` 是 ``[(obj, old_aliases, new_name), ...]``；旧别名要在改名**前**
    采集好（本函数按改名后的文档状态判断歧义）。若旧别名同时属于别的对象，
    说明引用归属无法确定，宁可保留原样，不抢别人的连线。

    只有存给游戏读的波次名字（``rwmap_wave_dispatch_wave``）迁到新名字；
    其它属性（含波次链 ``rwmap_wave_next``）一律迁到该对象的唯一编号。
    """
    if not records:
        return 0
    # 属性级目标：{id(obj): (新名字, 编号)}
    targets = {}
    for obj, _old, new in records:
        ref = stable_ref(doc, obj)
        targets[id(obj)] = (str(new or "").strip() or ref, ref)
    alias_to_obj: dict[str, object] = {}
    for obj, old, _new in records:
        # 只迁移「名字」型引用；编号引用本来就不受改名影响。
        for alias in set(old) | _name_aliases(obj):
            alias_to_obj.setdefault(str(alias).strip().lower(), obj)

    # 旧别名若现在还属于别的对象，引用归属有歧义 → 不动，避免把别人的线抢过来。
    ambiguous = set()
    current = {}
    for layer, obj in all_objects(doc):
        for alias in _aliases(obj):
            current.setdefault(alias, []).append(obj)
    for alias, obj in alias_to_obj.items():
        owners = [o for o in current.get(alias, []) if o is not obj]
        if owners:
            ambiguous.add(alias)

    changed = 0
    for layer, obj in all_objects(doc):
        props = obj.properties
        if props is None:
            continue
        layer_touched = False
        for prop in LINK_PROPS:
            raw = props.get(prop)
            if not raw:
                continue
            tokens = split_refs(raw)
            new_tokens = []
            touched = False
            for token in tokens:
                base = ref_name(token).lower()
                owner = alias_to_obj.get(base)
                if owner is None or base in ambiguous:
                    new_tokens.append(token)
                    continue
                new_name, ref = targets[id(owner)]
                value = new_name if prop in NAME_BASED_PROPS else ref
                if not value:
                    new_tokens.append(token)
                    continue
                suffix = token[len(ref_name(token)):]
                new_tokens.append(value + suffix)
                touched = True
            if touched:
                props.set(prop, ", ".join(new_tokens), "string")
                changed += 1
                layer_touched = True
        raw = str(props.get(WAVE_DISPATCH_WAVE_PROPERTY) or "").strip()
        if raw:
            owner = alias_to_obj.get(raw.lower())
            if (owner is not None and raw.lower() not in ambiguous
                    and targets[id(owner)][0]):
                props.set(WAVE_DISPATCH_WAVE_PROPERTY,
                          targets[id(owner)][0], "string")
                changed += 1
                layer_touched = True
        if layer_touched:
            layer.dirty = True
    return changed
