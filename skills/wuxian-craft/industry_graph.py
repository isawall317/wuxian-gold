#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WuxianCraft 配方超图与三市场全链成本离线分析。

只读现有 WuxianCraft_Data.lua，不联网、不修改插件或行情数据。
"""
import argparse
import hashlib
import io
import json
import math
import os
import sys
from collections import Counter
from dataclasses import dataclass


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
DEFAULT_DATA = os.path.join(ROOT, "AddOns", "WuxianCraft", "WuxianCraft_Data.lua")
AUCTION_HOUSES = ("horde", "alliance", "neutral")


@dataclass(frozen=True)
class Recipe:
    index: int
    item: int
    name: str
    recipe: str
    skill: int
    prof: str
    out: int
    reags: tuple
    prods: tuple
    yellow: int = 0
    gray: int = 0
    spec: str = ""
    spell: int = 0


@dataclass
class Graph:
    items: dict
    recipes: list
    node_ids: set
    producers: dict
    consumers: dict


@dataclass
class CostResult:
    unit_cost: dict
    selected_recipe: dict
    depth: dict
    iterations: int
    converged: bool


def _to_python(value, lua_type):
    if lua_type(value) != "table":
        return value
    result = {}
    for key, item in value.items():
        if isinstance(key, float) and key.is_integer():
            key = int(key)
        result[key] = _to_python(item, lua_type)
    if result and all(isinstance(key, int) for key in result):
        if set(result) == set(range(1, len(result) + 1)):
            return [result[index] for index in range(1, len(result) + 1)]
    return result


def load_lua_data(path=DEFAULT_DATA):
    """把只含数据的 Lua 快照转成普通 Python dict/list；需要 Lupa。"""
    try:
        from lupa import LuaRuntime, lua_type
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError("读取 Lua 数据需要 Lupa：py -3.12 -m pip install lupa") from exc
    with io.open(path, "r", encoding="utf-8-sig") as handle:
        source = handle.read()
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(source)
    data = lua.globals()["WuxianCraftData"]
    if lua_type(data) != "table":
        raise ValueError("数据文件没有设置 WuxianCraftData：%s" % path)
    result = _to_python(data, lua_type)
    if result.get("schemaVersion") != 2:
        raise ValueError("只支持 schemaVersion=2 的三市场数据")
    return result


def _int(value, default=0):
    try:
        return int(value or default)
    except (TypeError, ValueError):
        return default


def build_graph(data):
    """物品为节点，每个 rows 条目为一条保留全部产物的配方超边。"""
    items = {_int(item_id): dict(meta or {}) for item_id, meta in (data.get("items") or {}).items()}
    recipes = []
    node_ids = set(items)
    producers = {item_id: [] for item_id in node_ids}
    consumers = {item_id: [] for item_id in node_ids}
    for index, row in enumerate(data.get("rows") or []):
        reags = tuple((_int(pair[0]), _int(pair[1])) for pair in (row.get("reags") or []))
        prods = tuple((_int(pair[0]), _int(pair[1])) for pair in (row.get("prods") or []))
        item_id = _int(row.get("item"))
        out = _int(row.get("out"), 1)
        if item_id <= 0 or out <= 0 or not reags or not prods:
            raise ValueError("非法配方行 %d：item/out/reags/prods" % (index + 1))
        if any(iid <= 0 or qty <= 0 for iid, qty in reags + prods):
            raise ValueError("非法配方数量行 %d" % (index + 1))
        edge = Recipe(
            index=index,
            item=item_id,
            name=str(row.get("name") or items.get(item_id, {}).get("name") or item_id),
            recipe=str(row.get("recipe") or ""),
            skill=_int(row.get("sk")),
            prof=str(row.get("prof") or ""),
            out=out,
            reags=reags,
            prods=prods,
            yellow=_int(row.get("y")),
            gray=_int(row.get("g")),
            spec=str(row.get("spec") or ""),
            spell=_int(row.get("sp")),
        )
        recipes.append(edge)
        involved = {item_id}
        involved.update(iid for iid, _ in reags)
        involved.update(iid for iid, _ in prods)
        for iid in involved:
            node_ids.add(iid)
            items.setdefault(iid, {"name": str(iid)})
            producers.setdefault(iid, [])
            consumers.setdefault(iid, [])
        producers[item_id].append(edge)
        for reagent, _ in reags:
            consumers[reagent].append(edge)
    return Graph(items=items, recipes=recipes, node_ids=node_ids,
                 producers=producers, consumers=consumers)


def _market_entry(market_items, item_id):
    return (market_items or {}).get(item_id) or (market_items or {}).get(str(item_id)) or {}


def price_of(market_items, item_id):
    """只接受本市场正数有限最低价为已知价；0/缺失/负值均为未知。"""
    value = _market_entry(market_items, item_id).get("p")
    if isinstance(value, bool):
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return price if math.isfinite(price) and price > 0 else None


def _adjacency(graph):
    forward = {item_id: set() for item_id in graph.node_ids}
    reverse = {item_id: set() for item_id in graph.node_ids}
    for edge in graph.recipes:
        for reagent, _ in edge.reags:
            forward[reagent].add(edge.item)
            reverse[edge.item].add(reagent)
    return forward, reverse


def strongly_connected_components(graph):
    """迭代 Kosaraju，避免深配方链或环触发 Python 递归上限。"""
    forward, reverse = _adjacency(graph)
    visited = set()
    finish = []
    for start in sorted(graph.node_ids):
        if start in visited:
            continue
        visited.add(start)
        stack = [(start, False)]
        while stack:
            node, expanded = stack.pop()
            if expanded:
                finish.append(node)
                continue
            stack.append((node, True))
            for neighbor in sorted(forward[node], reverse=True):
                if neighbor not in visited:
                    visited.add(neighbor)
                    stack.append((neighbor, False))
    assigned = set()
    components = []
    for start in reversed(finish):
        if start in assigned:
            continue
        assigned.add(start)
        component = []
        stack = [start]
        while stack:
            node = stack.pop()
            component.append(node)
            for neighbor in sorted(reverse[node], reverse=True):
                if neighbor not in assigned:
                    assigned.add(neighbor)
                    stack.append(neighbor)
        components.append(tuple(sorted(component)))
    components.sort(key=lambda part: (part[0], len(part)))
    return components


def cyclic_components(graph):
    forward, _ = _adjacency(graph)
    return [part for part in strongly_connected_components(graph)
            if len(part) > 1 or any(node in forward[node] for node in part)]


def _recipe_candidate(edge, costs, depths):
    total = 0.0
    depth = 0
    for item_id, qty in edge.reags:
        unit = costs[item_id]
        if unit is None:
            return None
        total += unit * qty
        depth = max(depth, depths[item_id] or 0)
    return total / edge.out, depth + 1


def full_chain_costs(graph, market_items, fee_rate=0.05):
    """最便宜纯自制路径：叶子买价，中间品不拿直购价当自制成本。

    从已知叶子同步松弛；无外部的环保持未知，有外部的环只采用可追溯到叶子的
    路径。feeRate 是拍卖行卖方手续费，纯自制中间步骤不出售，所以不逐层乘
    手续费；真正卖出成品时才在销售净收入扣一次。fee_rate 保留在统一接口中。
    """
    del fee_rate
    costs = {}
    selected = {}
    depths = {}
    for item_id in sorted(graph.node_ids):
        if graph.producers.get(item_id):
            costs[item_id] = None
            depths[item_id] = None
        else:
            costs[item_id] = price_of(market_items, item_id)
            depths[item_id] = 0
        selected[item_id] = None
    max_rounds = len(graph.node_ids) + 1
    converged = False
    rounds = 0
    for rounds in range(1, max_rounds + 1):
        new_costs = dict(costs)
        new_selected = dict(selected)
        new_depths = dict(depths)
        for edge in graph.recipes:
            candidate = _recipe_candidate(edge, costs, depths)
            if candidate is None:
                continue
            unit, depth = candidate
            old = new_costs[edge.item]
            old_depth = new_depths[edge.item]
            old_recipe = new_selected[edge.item]
            better = old is None or unit < old
            tied_better = (
                old is not None and unit == old and
                (old_depth is None or depth < old_depth or
                 (depth == old_depth and (old_recipe is None or edge.index < old_recipe)))
            )
            if better or tied_better:
                new_costs[edge.item] = unit
                new_depths[edge.item] = depth
                new_selected[edge.item] = edge.index
        changed = (new_costs != costs or new_selected != selected or new_depths != depths)
        costs, selected, depths = new_costs, new_selected, new_depths
        if not changed:
            converged = True
            break
    return CostResult(unit_cost=costs, selected_recipe=selected, depth=depths,
                      iterations=rounds, converged=converged)


def best_acquisition_costs(graph, market_items, pure_costs):
    """另一口径：每个节点都允许市场直购与纯自制取较低者。"""
    result = {}
    for item_id in sorted(graph.node_ids):
        candidates = [value for value in (price_of(market_items, item_id),
                                          pure_costs.unit_cost.get(item_id)) if value is not None]
        result[item_id] = min(candidates) if candidates else None
    return result


def _input_cost(reags, unit_prices):
    total = 0.0
    for item_id, qty in reags:
        unit = unit_prices.get(item_id)
        if unit is None:
            return None
        total += unit * qty
    return total


def recipe_profits(graph, market_items, fee_rate=0.05, costs=None):
    """同一保守净售价下比较市场买料、纯自制与买/造取低三种成本。

    所有实际出售（成品或副产物）共用 p*0.95*(1-feeRate)；中间品直卖与
    最终成品出售各自计一次，纯自制仅作为投入不产生中间销售手续费。
    """
    costs = costs or full_chain_costs(graph, market_items, fee_rate)
    market_prices = {item_id: price_of(market_items, item_id) for item_id in graph.node_ids}
    best_prices = best_acquisition_costs(graph, market_items, costs)
    conservative_factor = 0.95 * (1.0 - fee_rate)
    rows = []
    for edge in graph.recipes:
        revenue = _input_cost(edge.prods, market_prices)
        revenue_net = revenue * conservative_factor if revenue is not None else None
        one_cost = _input_cost(edge.reags, market_prices)
        full_cost = _input_cost(edge.reags, costs.unit_cost)
        best_cost = _input_cost(edge.reags, best_prices)
        one_profit = revenue_net - one_cost if revenue_net is not None and one_cost is not None else None
        full_profit = revenue_net - full_cost if revenue_net is not None and full_cost is not None else None
        best_profit = revenue_net - best_cost if revenue_net is not None and best_cost is not None else None
        rows.append({
            "recipe_index": edge.index,
            "item": edge.item,
            "name": edge.name,
            "recipe": edge.recipe,
            "skill": edge.skill,
            "prof": edge.prof,
            "out": edge.out,
            "revenue_net": revenue_net,
            "conservative_factor": conservative_factor,
            "one_layer_cost": one_cost,
            "full_chain_cost": full_cost,
            "best_acquisition_cost": best_cost,
            "one_layer_profit": one_profit,
            "full_chain_profit": full_profit,
            "best_acquisition_profit": best_profit,
            "one_layer_roi": one_profit / one_cost if one_profit is not None and one_cost > 0 else None,
            "full_chain_roi": full_profit / full_cost if full_profit is not None and full_cost > 0 else None,
            "depth": costs.depth.get(edge.item),
        })
    return rows


def _name(graph, item_id):
    return str(graph.items.get(item_id, {}).get("name") or item_id)


def _brief(graph, item_id):
    return {"item": item_id, "name": _name(graph, item_id)}


def _number(entry, key):
    value = (entry or {}).get(key)
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _rounded(value, digits=4):
    return round(value, digits) if value is not None else None


def downstream_exposure(graph):
    """沿 原料→配方→主产物 遍历；visited 同时切断环和菱形重复路径。"""
    result = {}
    for start in sorted(graph.node_ids):
        descendants = set()
        seen_recipes = set()
        queue = [start]
        while queue:
            current = queue.pop()
            for edge in graph.consumers.get(current, []):
                if edge.index in seen_recipes:
                    continue
                seen_recipes.add(edge.index)
                descendants.add(edge.item)
                queue.append(edge.item)
        descendants.discard(start)
        result[start] = descendants
    return result


def leaf_requirements(graph, costs):
    """按已选最便宜路径展开叶子用量；depth 保证先算上游且不会沿环递归。"""
    result = {}
    order = sorted(graph.node_ids, key=lambda iid: (
        costs.depth.get(iid) is None, costs.depth.get(iid) or 0, iid))
    for item_id in order:
        if costs.unit_cost.get(item_id) is None:
            continue
        if not graph.producers.get(item_id):
            result[item_id] = {item_id: 1.0}
            continue
        recipe_index = costs.selected_recipe.get(item_id)
        if recipe_index is None:
            continue
        edge = graph.recipes[recipe_index]
        expanded = {}
        complete = True
        for reagent, qty in edge.reags:
            requirements = result.get(reagent)
            if requirements is None:
                complete = False
                break
            for leaf, leaf_qty in requirements.items():
                expanded[leaf] = expanded.get(leaf, 0.0) + leaf_qty * qty / edge.out
        if complete:
            result[item_id] = expanded
    return result


def alternative_routes(graph, costs):
    """同物品已知纯自制路线，比较最便宜与次便宜；缺价路线不猜成本。"""
    output = []
    for item_id in sorted(graph.node_ids):
        edges = graph.producers.get(item_id, [])
        if len(edges) < 2:
            continue
        routes = []
        for edge in edges:
            total = _input_cost(edge.reags, costs.unit_cost)
            if total is None:
                continue
            routes.append({
                "recipe_index": edge.index,
                "recipe": edge.recipe,
                "skill": edge.skill,
                "prof": edge.prof,
                "unit_cost": total / edge.out,
            })
        if len(routes) < 2:
            continue
        routes.sort(key=lambda row: (row["unit_cost"], row["recipe_index"]))
        cheapest, second = routes[0]["unit_cost"], routes[1]["unit_cost"]
        gap = second - cheapest
        output.append({
            **_brief(graph, item_id),
            "known_routes": len(routes),
            "all_routes": len(edges),
            "multi_profession": len({edge.skill for edge in edges}) > 1,
            "cheapest_cost": _rounded(cheapest),
            "second_cost": _rounded(second),
            "gap": _rounded(gap),
            "gap_pct": _rounded(gap / cheapest * 100.0) if cheapest > 0 else None,
            "cheapest_recipe": routes[0]["recipe"],
            "cheapest_prof": routes[0]["prof"],
            "second_recipe": routes[1]["recipe"],
            "second_prof": routes[1]["prof"],
            "routes": [{**row, "unit_cost": _rounded(row["unit_cost"])} for row in routes],
        })
    output.sort(key=lambda row: (-(row["gap_pct"] or -1), -row["gap"], row["item"]))
    return output


def intermediate_uplift(graph, market_items, profit_rows, costs, fee_rate=0.05):
    """中间品继续制造的单位净价值，减去同市场直接保守净卖价。"""
    factor = 0.95 * (1.0 - fee_rate)
    output = []
    for edge in graph.recipes:
        row = profit_rows[edge.index]
        revenue_net = row["revenue_net"]
        full_cost = row["full_chain_cost"]
        if revenue_net is None or full_cost is None:
            continue
        for reagent, qty in edge.reags:
            if not graph.producers.get(reagent):
                continue
            direct_price = price_of(market_items, reagent)
            reagent_cost = costs.unit_cost.get(reagent)
            if direct_price is None or reagent_cost is None:
                continue
            other_cost = full_cost - reagent_cost * qty
            continuation = (revenue_net - other_cost) / qty
            direct_net = direct_price * factor
            uplift = continuation - direct_net
            if uplift <= 0:
                continue
            output.append({
                **_brief(graph, reagent),
                "recipe_index": edge.index,
                "recipe": edge.recipe,
                "product": edge.item,
                "product_name": edge.name,
                "consumer_prof": edge.prof,
                "producer_profs": sorted({producer.prof for producer in graph.producers[reagent]}),
                "cross_profession": any(producer.skill != edge.skill for producer in graph.producers[reagent]),
                "reagent_qty": qty,
                "direct_net": _rounded(direct_net),
                "continuation_value": _rounded(continuation),
                "uplift": _rounded(uplift),
            })
    output.sort(key=lambda row: (-row["uplift"], row["item"], row["recipe_index"]))
    return output


def _market_metrics(graph, item_id, market_items):
    entry = _market_entry(market_items, item_id)
    price = price_of(market_items, item_id)
    reference = _number(entry, "ref")
    return {
        "price": price,
        "qty": _number(entry, "qty"),
        "reference": reference if reference and reference > 0 else None,
        "change": _number(entry, "ch"),
        "rank": _number(entry, "tr"),
        "tv": _number(entry, "tv"),
        "tv_present": "tv" in entry and _number(entry, "tv") is not None,
    }


def _signal_item(graph, item_id, metrics):
    price_ratio = (metrics["price"] / metrics["reference"]
                   if metrics["price"] is not None and metrics["reference"] else None)
    return {
        **_brief(graph, item_id),
        "p": _rounded(metrics["price"]),
        "qty": _rounded(metrics["qty"]),
        "ref": _rounded(metrics["reference"]),
        "price_ref_ratio": _rounded(price_ratio, 4),
        "ch": _rounded(metrics["change"]),
        "tr": _rounded(metrics["rank"]),
        "tv": _rounded(metrics["tv"]),
    }


def quantity_price_signals(graph, market_items, top=10, exposure=None):
    """量价候选；qty 只是在售供给代理，tv 缺失不参与成交强弱判断。"""
    metrics = {item_id: _market_metrics(graph, item_id, market_items)
               for item_id in graph.node_ids}
    high_weak = []
    active_low = []
    for item_id in sorted(graph.node_ids):
        m = metrics[item_id]
        ratio = (m["price"] / m["reference"]
                 if m["price"] is not None and m["reference"] else None)
        if ratio is not None and ratio >= 1.2 and m["tv_present"] and m["rank"] is not None and m["rank"] < 50:
            high_weak.append({**_signal_item(graph, item_id, m), "confidence": "external_estimate"})
        if (m["price"] and m["tv"] is not None and m["tv"] > 0 and
                m["rank"] is not None and m["rank"] >= 90 and m["qty"] is not None):
            daily_units = m["tv"] / m["price"]
            if daily_units > 0:
                stock_days = m["qty"] / daily_units
                if stock_days < 0.2:
                    row = _signal_item(graph, item_id, m)
                    row["estimated_daily_units"] = _rounded(daily_units, 4)
                    row["stock_days"] = _rounded(stock_days, 4)
                    row["confidence"] = "external_estimate"
                    active_low.append(row)
    high_weak.sort(key=lambda row: (-row["price_ref_ratio"], row["tr"], row["tv"], row["item"]))
    active_low.sort(key=lambda row: (row["stock_days"], -row["tv"], row["item"]))

    exposure = exposure if exposure is not None else downstream_exposure(graph)
    tight_quiet = []
    for upstream in sorted(graph.node_ids):
        up = metrics[upstream]
        up_ratio = (up["price"] / up["reference"]
                    if up["price"] is not None and up["reference"] else None)
        if up_ratio is None or up_ratio < 1.2 or up["qty"] is None or up["qty"] > 20:
            continue
        for downstream in sorted(exposure[upstream]):
            down = metrics[downstream]
            down_ratio = (down["price"] / down["reference"]
                          if down["price"] is not None and down["reference"] else None)
            if down_ratio is None or down_ratio > 1.05:
                continue
            tight_quiet.append({
                "upstream": upstream,
                "upstream_name": _name(graph, upstream),
                "upstream_p": _rounded(up["price"]),
                "upstream_qty": _rounded(up["qty"]),
                "upstream_ref": _rounded(up["reference"]),
                "upstream_price_ref_ratio": _rounded(up_ratio, 4),
                "upstream_tv": _rounded(up["tv"]),
                "upstream_tv_present": up["tv_present"],
                "downstream": downstream,
                "downstream_name": _name(graph, downstream),
                "downstream_p": _rounded(down["price"]),
                "downstream_qty": _rounded(down["qty"]),
                "downstream_ref": _rounded(down["reference"]),
                "downstream_price_ref_ratio": _rounded(down_ratio, 4),
                "confidence": "external_estimate" if up["tv_present"] else "low",
            })
    tight_quiet.sort(key=lambda row: (
        -row["upstream_price_ref_ratio"], row["upstream_qty"],
        row["downstream_price_ref_ratio"], row["upstream"], row["downstream"]))
    return {
        "high_price_weak_turnover": high_weak[:top],
        "active_low_supply": active_low[:top],
        "tight_upstream_quiet_downstream": tight_quiet[:top],
    }


def _profit_record(row):
    keys = ("recipe_index", "item", "name", "recipe", "skill", "prof", "out",
            "revenue_net", "one_layer_cost", "full_chain_cost", "best_acquisition_cost",
            "one_layer_profit", "full_chain_profit", "best_acquisition_profit",
            "one_layer_roi", "full_chain_roi", "depth")
    result = {key: row[key] for key in keys}
    for key in ("revenue_net", "one_layer_cost", "full_chain_cost", "best_acquisition_cost",
                "one_layer_profit", "full_chain_profit", "best_acquisition_profit"):
        result[key] = _rounded(result[key])
    for key in ("one_layer_roi", "full_chain_roi"):
        result[key] = _rounded(result[key] * 100.0 if result[key] is not None else None)
    result["profit_delta"] = _rounded(row["full_chain_profit"] - row["one_layer_profit"])
    return result


def _bottlenecks(graph, market_items, costs, requirements, exposure):
    output = []
    for product, leaves in requirements.items():
        if not graph.producers.get(product):
            continue
        total_cost = costs.unit_cost.get(product)
        if not total_cost:
            continue
        for leaf, required_qty in leaves.items():
            leaf_price = price_of(market_items, leaf)
            leaf_qty = _number(_market_entry(market_items, leaf), "qty")
            if leaf_price is None or leaf_qty is None:
                continue
            share = leaf_price * required_qty / total_cost
            if share < 0.2 or leaf_qty > 100:
                continue
            output.append({
                "product": product,
                "product_name": _name(graph, product),
                "leaf": leaf,
                "leaf_name": _name(graph, leaf),
                "required_qty": _rounded(required_qty, 4),
                "leaf_p": _rounded(leaf_price),
                "leaf_qty": _rounded(leaf_qty),
                "cost_share_pct": _rounded(share * 100.0),
                "product_recipe_routes": len(graph.producers.get(product, [])),
                "leaf_downstream_count": len(exposure[leaf]),
                "consumer_professions": sorted({edge.prof for edge in graph.consumers.get(leaf, [])}),
            })
    output.sort(key=lambda row: (-row["cost_share_pct"], row["leaf_qty"],
                                 -row["leaf_downstream_count"], row["product"], row["leaf"]))
    return output


def explain_item(graph, market_items, costs, requirements, exposure, item_id, fee_rate):
    if item_id not in graph.node_ids:
        return {"item": item_id, "found": False}
    selected_index = costs.selected_recipe.get(item_id)
    selected = graph.recipes[selected_index] if selected_index is not None else None
    direct = price_of(market_items, item_id)
    craft = costs.unit_cost.get(item_id)
    leaves = []
    total = costs.unit_cost.get(item_id)
    for leaf, qty in sorted((requirements.get(item_id) or {}).items()):
        leaf_price = price_of(market_items, leaf)
        leaves.append({
            **_brief(graph, leaf),
            "required_qty": _rounded(qty, 4),
            "p": _rounded(leaf_price),
            "qty": _rounded(_number(_market_entry(market_items, leaf), "qty")),
            "cost_share_pct": _rounded(leaf_price * qty / total * 100.0)
                if leaf_price is not None and total else None,
        })
    downstream = sorted(exposure[item_id], key=lambda iid: (
        -(_number(_market_entry(market_items, iid), "tv") or -1), iid))
    return {
        **_brief(graph, item_id),
        "found": True,
        "direct_market_price": _rounded(direct),
        "pure_craft_unit_cost": _rounded(craft),
        "best_acquisition_unit_cost": _rounded(min(
            [value for value in (direct, craft) if value is not None], default=None)
            if direct is not None or craft is not None else None),
        "depth": costs.depth.get(item_id),
        "route_count": len(graph.producers.get(item_id, [])),
        "selected_recipe": None if selected is None else {
            "recipe_index": selected.index,
            "recipe": selected.recipe,
            "prof": selected.prof,
            "out": selected.out,
            "reags": [{"item": iid, "name": _name(graph, iid), "qty": qty}
                      for iid, qty in selected.reags],
            "prods": [{"item": iid, "name": _name(graph, iid), "qty": qty}
                      for iid, qty in selected.prods],
        },
        "leaf_inputs": leaves,
        "downstream_count": len(exposure[item_id]),
        "downstream": [_brief(graph, iid) for iid in downstream],
        "fee_rate": fee_rate,
    }


def analyze_market(graph, market_name, market, fee_rate=0.05, top=10, item_ids=()):
    market_items = market.get("items") or {}
    costs = full_chain_costs(graph, market_items, fee_rate)
    if not costs.converged:
        raise RuntimeError("%s 全链成本在 %d 轮后仍未收敛，不输出误导成本" % (market_name, costs.iterations))
    profit_rows = recipe_profits(graph, market_items, fee_rate, costs)
    exposure = downstream_exposure(graph)
    requirements = leaf_requirements(graph, costs)
    both = [row for row in profit_rows
            if row["one_layer_profit"] is not None and row["full_chain_profit"] is not None]
    traps = [row for row in both
             if row["one_layer_profit"] > 0 and row["full_chain_profit"] < row["one_layer_profit"]]
    traps.sort(key=lambda row: (row["full_chain_profit"] - row["one_layer_profit"], row["recipe_index"]))
    hidden = [row for row in both if row["one_layer_profit"] <= 0 < row["full_chain_profit"]]
    hidden.sort(key=lambda row: (-row["full_chain_profit"], row["recipe_index"]))
    improvements = [row for row in both
                    if row["one_layer_profit"] > 0 and row["full_chain_profit"] > row["one_layer_profit"]]
    improvements.sort(key=lambda row: (row["one_layer_profit"] - row["full_chain_profit"], row["recipe_index"]))

    profession_counts = Counter((edge.skill, edge.prof) for edge in graph.recipes)
    cross_recipes = set()
    cross_pairs = Counter()
    for edge in graph.recipes:
        for reagent, _ in edge.reags:
            for producer in graph.producers.get(reagent, []):
                if producer.skill != edge.skill:
                    cross_recipes.add(edge.index)
                    cross_pairs[(producer.skill, producer.prof, edge.skill, edge.prof)] += 1
    cross_pair_rows = [{
        "producer_skill": producer_skill,
        "producer_prof": producer_prof,
        "consumer_skill": consumer_skill,
        "consumer_prof": consumer_prof,
        "dependencies": count,
    } for (producer_skill, producer_prof, consumer_skill, consumer_prof), count in cross_pairs.items()]
    cross_pair_rows.sort(key=lambda row: (-row["dependencies"], row["producer_skill"], row["consumer_skill"]))
    leaves = [item_id for item_id in graph.node_ids if not graph.producers.get(item_id)]
    unpriced_leaves = sorted(item_id for item_id in leaves if price_of(market_items, item_id) is None)
    cycles = [{
        "size": len(component),
        "items": [{
            **_brief(graph, item_id),
            "direct_market_price": _rounded(price_of(market_items, item_id)),
            "pure_craft_unit_cost": _rounded(costs.unit_cost.get(item_id)),
        } for item_id in component],
    } for component in cyclic_components(graph)]
    one_known = [row for row in profit_rows if row["one_layer_profit"] is not None]
    full_known = [row for row in profit_rows if row["full_chain_profit"] is not None]
    best_known = [row for row in profit_rows if row["best_acquisition_profit"] is not None]
    tv_known = sum(1 for item_id in graph.node_ids if _market_metrics(graph, item_id, market_items)["tv_present"])

    exposure_rows = []
    selected_profit_by_item = {}
    for item_id, recipe_index in costs.selected_recipe.items():
        if recipe_index is not None:
            selected_profit_by_item[item_id] = profit_rows[recipe_index]["full_chain_profit"]
    for item_id in sorted(graph.node_ids):
        descendants = exposure[item_id]
        if not descendants:
            continue
        tv_values = [_number(_market_entry(market_items, iid), "tv") for iid in descendants]
        positive_profits = [selected_profit_by_item.get(iid) for iid in descendants]
        positive_profits = [value for value in positive_profits if value is not None and value > 0]
        sample = sorted(descendants, key=lambda iid: (
            -(_number(_market_entry(market_items, iid), "tv") or -1), iid))[:8]
        exposure_rows.append({
            **_brief(graph, item_id),
            "is_leaf": not bool(graph.producers.get(item_id)),
            "route_count": len(graph.producers.get(item_id, [])),
            "downstream_count": len(descendants),
            "downstream_tv_known": sum(value is not None for value in tv_values),
            "downstream_tv_sum": _rounded(sum(value for value in tv_values if value is not None)),
            "downstream_positive_full_profit_sum": _rounded(sum(positive_profits)),
            "p": _rounded(price_of(market_items, item_id)),
            "qty": _rounded(_number(_market_entry(market_items, item_id), "qty")),
            "downstream_sample": [_brief(graph, iid) for iid in sample],
        })
    exposure_rows.sort(key=lambda row: (-row["downstream_count"], -row["downstream_tv_sum"],
                                        row["item"]))

    alternatives = alternative_routes(graph, costs)
    uplift = intermediate_uplift(graph, market_items, profit_rows, costs, fee_rate)
    signals = quantity_price_signals(graph, market_items, top, exposure)
    focus = []
    for item_id in dict.fromkeys([13468] + list(item_ids)):
        if item_id in graph.node_ids:
            focus.append(explain_item(graph, market_items, costs, requirements, exposure, item_id, fee_rate))
    return {
        "market": market_name,
        "market_key": market.get("market"),
        "observedCst": market.get("observedCst"),
        "complete": bool(market.get("complete")),
        "missing": bool(market.get("missing")),
        "topology": {
            "nodes": len(graph.node_ids),
            "recipes": len(graph.recipes),
            "professions": len(profession_counts),
            "profession_distribution": [
                {"skill": skill, "prof": prof, "recipes": count}
                for (skill, prof), count in sorted(profession_counts.items())],
            "multi_output_recipes": sum(len(edge.prods) > 1 for edge in graph.recipes),
            "cross_profession_recipes": len(cross_recipes),
            "cross_profession_dependency_pairs": cross_pair_rows,
            "max_depth": max((depth for depth in costs.depth.values() if depth is not None), default=None),
            "cyclic_scc_count": len(cycles),
            "cyclic_nodes": sum(cycle["size"] for cycle in cycles),
            "shared_intermediates": sum(bool(graph.producers.get(item_id)) and
                                        len(graph.consumers.get(item_id, [])) >= 2 for item_id in graph.node_ids),
            "multi_recipe_items": sum(len(graph.producers.get(item_id, [])) > 1 for item_id in graph.node_ids),
            "multi_profession_items": sum(len({edge.skill for edge in graph.producers.get(item_id, [])}) > 1
                                          for item_id in graph.node_ids),
            "leaf_nodes": len(leaves),
            "unpriced_nodes": sum(price_of(market_items, item_id) is None for item_id in graph.node_ids),
            "unpriced_leaves": len(unpriced_leaves),
            "unpriced_leaf_examples": [_brief(graph, item_id) for item_id in unpriced_leaves[:top]],
            "tv_coverage": tv_known,
            "tv_positive": sum((_number(_market_entry(market_items, item_id), "tv") or 0) > 0
                               for item_id in graph.node_ids),
        },
        "cycles": cycles,
        "cost_summary": {
            "iterations": costs.iterations,
            "converged": costs.converged,
            "known_costs": sum(value is not None for value in costs.unit_cost.values()),
            "unknown_costs": sum(value is None for value in costs.unit_cost.values()),
        },
        "profit_summary": {
            "one_layer_evaluable": len(one_known),
            "full_chain_evaluable": len(full_known),
            "best_acquisition_evaluable": len(best_known),
            "both_evaluable": len(both),
            "one_layer_positive": sum(row["one_layer_profit"] > 0 for row in one_known),
            "full_chain_positive": sum(row["full_chain_profit"] > 0 for row in full_known),
            "best_acquisition_positive": sum(row["best_acquisition_profit"] > 0 for row in best_known),
            "trap_count": len(traps),
            "hidden_count": len(hidden),
            "improvement_count": len(improvements),
        },
        "profit_traps": [_profit_record(row) for row in traps[:top]],
        "hidden_full_chain_candidates": [_profit_record(row) for row in hidden[:top]],
        "full_chain_improvements": [_profit_record(row) for row in improvements[:top]],
        "exposure": exposure_rows[:top],
        "bottlenecks": _bottlenecks(graph, market_items, costs, requirements, exposure)[:top],
        "alternatives": alternatives[:top],
        "intermediate_uplift": uplift[:top],
        "signals": signals,
        "focus_items": focus,
    }


def analyze_data(data, market_names=AUCTION_HOUSES, top=10, item_ids=()):
    graph = build_graph(data)
    return {
        "source": {
            "schemaVersion": data.get("schemaVersion"),
            "generatedCst": data.get("generatedCst"),
            "feeRate": data.get("feeRate"),
            "fields": {
                "p": "本市场当前最低挂单价（铜）；p<=0 为缺价",
                "qty": "当前在售数量，只是供给代理，不是需求量",
                "ch": "24h 涨跌百分比（本分析不单独作为强信号）",
                "ref": "7 日参考中位价（铜）",
                "tr": "外部流动性/活跃指数 0-100",
                "tv": "外部 24h 成交额（铜）；键缺失为未知，不等于 0",
                "mv": "文档含义存在冲突，本分析不使用",
            },
            "cost_model": "full_chain=叶子市场买价、有主产物配方的中间品只走最便宜纯自制路径；"
                         "best_acquisition=每个节点再与本市场直购价取较低者",
            "sale_model": "静态快照无次低价，保守售价=p*0.95；净收入=所有产物保守售价*(1-feeRate)",
            "cycle_model": "迭代 Kosaraju 报 SCC；成本用同步松弛，只接受可追溯到已知叶子的路径",
        },
        "markets": {
            market_name: analyze_market(graph, market_name, data["markets"][market_name],
                                        float(data["feeRate"]), top, item_ids)
            for market_name in market_names
        },
    }


def _money(value):
    if value is None:
        return "—"
    return "%.2fG" % (value / 10000.0)


def _print_profit_table(title, rows):
    print("\n%s" % title)
    print("| ID | 物品 | 专业 | 一层利润 | 纯自制全链利润 | 买或造最优利润 |")
    print("|---:|---|---|---:|---:|---:|")
    for row in rows:
        print("| %d | %s | %s | %s | %s | %s |" % (
            row["item"], row["name"], row["prof"], _money(row["one_layer_profit"]),
            _money(row["full_chain_profit"]), _money(row["best_acquisition_profit"])))


def render_human(result):
    print("产业链离线原型 · 数据生成 %s · feeRate=%s" % (
        result["source"]["generatedCst"], result["source"]["feeRate"]))
    for market_name, row in result["markets"].items():
        topo = row["topology"]
        summary = row["profit_summary"]
        print("\n# %s · 观测 %s" % (market_name, row["observedCst"]))
        print("节点 %(nodes)d · 配方 %(recipes)d · 专业 %(professions)d · 最大深度 %(max_depth)s · "
              "环SCC %(cyclic_scc_count)d · 共享中间品 %(shared_intermediates)d · "
              "多配方物品 %(multi_recipe_items)d · 缺价叶子 %(unpriced_leaves)d" % topo)
        print("一层可算 %(one_layer_evaluable)d / 盈利 %(one_layer_positive)d · "
              "全链可算 %(full_chain_evaluable)d / 盈利 %(full_chain_positive)d · "
              "陷阱 %(trap_count)d · 一层非正而全链正 %(hidden_count)d" % summary)
        _print_profit_table("纯自制压力测试（一层正、纯自制全链更差）", row["profit_traps"])
        _print_profit_table("一层非正、全链转正", row["hidden_full_chain_candidates"])
        print("\n上游暴露（前 %d）" % len(row["exposure"]))
        print("| ID | 物品 | 下游数 | 下游tv已知 | 在售 |")
        print("|---:|---|---:|---:|---:|")
        for item in row["exposure"]:
            print("| %d | %s | %d | %d | %s |" % (
                item["item"], item["name"], item["downstream_count"],
                item["downstream_tv_known"], item["qty"]))
        print("\n活跃但在售浅 / 价高成交弱 / 上游紧下游未反应：%d / %d / %d" % (
            len(row["signals"]["active_low_supply"]),
            len(row["signals"]["high_price_weak_turnover"]),
            len(row["signals"]["tight_upstream_quiet_downstream"])))
    print("\n口径：纯自制全链更差只说明中间品不值得自制；买或造最优口径允许本市场直购。"
          "qty 是在售供给代理；利润是静态估算，不是成交或收益保证。")


def _positive_top(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--top 必须是正整数") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("--top 必须是正整数")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default=DEFAULT_DATA, help="WuxianCraft_Data.lua 路径")
    parser.add_argument("--market", choices=AUCTION_HOUSES + ("all",), default="all")
    parser.add_argument("--top", type=_positive_top, default=10, help="每个候选榜最多条数")
    parser.add_argument("--item", type=int, action="append", default=[], help="额外展开物品 ID，可重复")
    parser.add_argument("--json", action="store_true", help="输出确定性 JSON")
    parser.add_argument("--output", help="将 JSON 写入此路径（不指定则打印）")
    args = parser.parse_args(argv)
    market_names = AUCTION_HOUSES if args.market == "all" else (args.market,)
    data = load_lua_data(args.data)
    result = analyze_data(data, market_names, args.top, args.item)
    try:
        result["source"]["data_file"] = os.path.relpath(os.path.abspath(args.data), ROOT)
    except ValueError:
        result["source"]["data_file"] = os.path.abspath(args.data)
    with io.open(args.data, "rb") as handle:
        result["source"]["sha256"] = hashlib.sha256(handle.read()).hexdigest()
    if args.json or args.output:
        encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2,
                             allow_nan=False) + "\n"
        if args.output:
            with io.open(args.output, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(encoded)
        else:
            sys.stdout.write(encoded)
    else:
        render_human(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
