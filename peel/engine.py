"""揭点验样核心判定：相容印况、可签性、安全点与锁定检查计划。"""
from dataclasses import dataclass

from design.drafts import label
from paper.sides import check_paper_position

PEEL_COLORS = ('red', 'blue', 'blank')
PERMISSIONS = ('locked', 'self', 'both')


def parse_points(width, raw):
    if not isinstance(raw, list) or not raw:
        raise ValueError('points 需要非空整数数组')
    points = []
    for value in raw:
        if isinstance(value, str) and value.lstrip('-').isdigit():
            value = int(value)
        if type(value) is not int:
            raise ValueError('点位需要整数毫米')
        check_paper_position(width, value)
        if value in points:
            raise ValueError('点位需要互异')
        points.append(value)
    return points


def parse_candidates(points, raw):
    if not isinstance(raw, list) or not raw:
        raise ValueError('candidates 需要非空对象数组')
    candidates = []
    names = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('候选印况需要对象')
        name = label(item.get('name'), '候选名称')
        if name in names:
            raise ValueError('候选印况名称需要互异')
        names.add(name)
        colors = item.get('colors')
        if not isinstance(colors, list) or len(colors) != len(points):
            raise ValueError('候选颜色数组长度须与点位一致')
        if any(color not in PEEL_COLORS for color in colors):
            raise ValueError('候选颜色只能是 red、blue 或 blank')
        candidates.append({'name': name, 'colors': list(colors)})
    return candidates


@dataclass(frozen=True)
class PeelEngine:
    width: int
    points: list
    candidates: list

    def index(self, point_mm):
        if isinstance(point_mm, str) and point_mm.lstrip('-').isdigit():
            point_mm = int(point_mm)
        if type(point_mm) is not int or point_mm not in self.points:
            raise LookupError('点位不在本次发行范围内')
        return self.points.index(point_mm)

    def state(self, observations):
        """按实读顺序过滤后返回 (相容候选下标集合, 已揭点下标集合)。"""
        compatible = set(range(len(self.candidates)))
        peeled = set()
        for observation in observations:
            idx = self.index(observation['point_mm'])
            if idx in peeled:
                raise ValueError('该点已揭，不能再揭')
            observed = observation['observed']
            if observed not in PEEL_COLORS:
                raise ValueError('实读只能是 red、blue 或 blank')
            survivors = {c for c in compatible
                         if self.candidates[c]['colors'][idx] == observed}
            if not survivors:
                return compatible, peeled
            compatible = survivors
            peeled.add(idx)
        return compatible, peeled

    def pair(self, compatible, red_mm, blue_mm):
        red_idx, blue_idx = self.index(red_mm), self.index(blue_mm)
        if red_idx == blue_idx:
            raise ValueError('红蓝色标须为两个不同的留存点')
        for idx in (red_idx, blue_idx):
            if any(self.candidates[c]['colors'][idx] == 'blank' for c in compatible):
                raise ValueError('确认点对在相容印况中存在空点')
        if any(self.candidates[c]['colors'][red_idx] != 'red' for c in compatible):
            raise ValueError('红色标在相容印况中颜色不一致')
        if any(self.candidates[c]['colors'][blue_idx] != 'blue' for c in compatible):
            raise ValueError('蓝色标在相容印况中颜色不一致')
        return red_idx, blue_idx

    def has_pair(self, compatible, peeled):
        unpeeled = [idx for idx in range(len(self.points)) if idx not in peeled]
        for red_idx in unpeeled:
            if any(self.candidates[c]['colors'][red_idx] != 'red' for c in compatible):
                continue
            for blue_idx in unpeeled:
                if blue_idx == red_idx:
                    continue
                if all(self.candidates[c]['colors'][blue_idx] == 'blue' for c in compatible):
                    return red_idx, blue_idx
        return None

    def winnable(self, compatible, peeled, memo=None):
        """该状态下是否仍有办法完成签样（可直接确认或存在安全点）。"""
        if memo is None:
            memo = {}
        key = (frozenset(compatible), frozenset(peeled))
        if key in memo:
            return memo[key]
        if self.has_pair(compatible, peeled) is not None:
            memo[key] = True
            return True
        for idx in range(len(self.points)):
            if idx in peeled:
                continue
            branch_colors = {self.candidates[c]['colors'][idx] for c in compatible}
            if all(self.winnable(compatible & self._matching(idx, color), peeled | {idx}, memo)
                   for color in branch_colors):
                memo[key] = True
                return True
        memo[key] = False
        return False

    def _matching(self, idx, color):
        return {c for c in range(len(self.candidates))
                if self.candidates[c]['colors'][idx] == color}

    def safe_indices(self, compatible, peeled):
        safe = []
        for idx in range(len(self.points)):
            if idx in peeled:
                continue
            branch_colors = {self.candidates[c]['colors'][idx] for c in compatible}
            if all(self.winnable(compatible & self._matching(idx, color), peeled | {idx})
                   for color in branch_colors):
                safe.append(idx)
        return safe

    def safe_points(self, compatible, peeled):
        return [self.points[idx] for idx in self.safe_indices(compatible, peeled)]

    def compatible_names(self, compatible):
        return [self.candidates[idx]['name'] for idx in sorted(compatible)]

    def build_plan(self, compatible=None, peeled=None, memo=None):
        """发行时锁定的逐读数分支检查计划。"""
        if compatible is None:
            compatible = set(range(len(self.candidates)))
        if peeled is None:
            peeled = frozenset()
        if memo is None:
            memo = {}
        key = (frozenset(compatible), frozenset(peeled))
        if key in memo:
            return memo[key]
        direct = self.has_pair(compatible, peeled)
        if direct is not None:
            plan = {'confirm': {'red_mm': self.points[direct[0]],
                                'blue_mm': self.points[direct[1]]}}
            memo[key] = plan
            return plan
        safe = self.safe_indices(compatible, peeled)
        point_mm = self.points[safe[0]]
        idx = safe[0]
        branches = {}
        for color in sorted({self.candidates[c]['colors'][idx] for c in compatible}):
            branches[color] = self.build_plan(compatible & self._matching(idx, color),
                                              peeled | {idx}, memo)
        plan = {'point_mm': point_mm, 'branches': branches}
        memo[key] = plan
        return plan

    def plan_point(self, plan, observations):
        """按实读沿锁定计划查到当前应揭点；计划要求确认时返回 None。"""
        node = plan
        for observation in observations:
            if 'point_mm' not in node or observation['point_mm'] != node['point_mm']:
                raise ValueError('实读顺序与锁定检查计划不符')
            node = node['branches'][observation['observed']]
        return node.get('point_mm')

    def dead_end_reason(self):
        compatible = set(range(len(self.candidates)))
        pair = self.has_pair(compatible, set())
        if pair is not None:
            return None
        for idx in range(len(self.points)):
            colors = {self.candidates[c]['colors'][idx] for c in compatible}
            if len(colors) < len(PEEL_COLORS):
                missing = [color for color in PEEL_COLORS if color not in colors]
                return (f'无路可签：{self.points[idx]} mm 点缺少读数分支 {"、".join(missing)}，'
                        '该分支没有可确认的留存红蓝点对')
        return '无路可签：所有候选印况在全部点位均无共同的留存红蓝点对，任何揭点分支都无法完成签样'
