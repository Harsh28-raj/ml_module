"""Normalized camera regions and finite counting-line crossings."""
import math
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Point(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


def side(a, b, point):
    return (b.x - a.x) * (point.y - a.y) - (b.y - a.y) * (point.x - a.x)


def intersects(a, b, c, d):
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def edges_touch(a, b, c, d):
    if intersects(a, b, c, d):
        return True
    for start, end, point in [(a,b,c), (a,b,d), (c,d,a), (c,d,b)]:
        if abs(side(start,end,point)) < 1e-9 and min(start.x,end.x) <= point.x <= max(start.x,end.x) and min(start.y,end.y) <= point.y <= max(start.y,end.y):
            return True
    return False


class Region(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=60)
    kind: Literal['include', 'exclude']
    points: list[Point] = Field(min_length=3, max_length=16)

    @model_validator(mode='after')
    def valid_polygon(self):
        n = len(self.points)
        if len({(p.x, p.y) for p in self.points}) != n:
            raise ValueError('Polygon corners must be distinct')
        area = abs(sum(self.points[i].x * self.points[(i+1) % n].y - self.points[(i+1) % n].x * self.points[i].y for i in range(n))) / 2
        if area < 0.000001:
            raise ValueError('Polygon must have nonzero area')
        for i in range(n):
            for j in range(i+1, n):
                if j == i+1 or (i == 0 and j == n-1):
                    continue
                if edges_touch(self.points[i], self.points[(i+1) % n], self.points[j], self.points[(j+1) % n]):
                    raise ValueError('Polygon must not intersect itself')
        return self


class CountingLine(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=60)
    points: list[Point] = Field(min_length=2, max_length=2)

    @model_validator(mode='after')
    def distinct_endpoints(self):
        a, b = self.points
        if math.hypot(b.x-a.x, b.y-a.y) < .001:
            raise ValueError('Line endpoints must be distinct')
        return self


class Calibration(BaseModel):
    enabled: bool = False
    reference_width: int = Field(default=1920, ge=1, le=8192)
    reference_height: int = Field(default=1080, ge=1, le=8192)
    regions: list[Region] = Field(default_factory=list, max_length=12)
    lines: list[CountingLine] = Field(default_factory=list, max_length=8)

    @model_validator(mode='after')
    def unique_ids(self):
        ids = [item.id for item in [*self.regions, *self.lines]]
        if len(ids) != len(set(ids)):
            raise ValueError('Region and line IDs must be unique')
        return self

    def check_aspect(self, width, height):
        if self.enabled and abs((width / height) / (self.reference_width / self.reference_height) - 1) > .03:
            raise ValueError('Camera calibration aspect ratio does not match video. Correct calibration and upload again.')


def inside(point, polygon):
    # Ray casting, with points on a boundary considered inside.
    result = False
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        if abs(side(a, b, point)) < 1e-9 and min(a.x,b.x) <= point.x <= max(a.x,b.x) and min(a.y,b.y) <= point.y <= max(a.y,b.y):
            return True
        if (a.y > point.y) != (b.y > point.y):
            x = (b.x-a.x) * (point.y-a.y) / (b.y-a.y) + a.x
            if point.x < x:
                result = not result
    return result


def allowed_center(point, calibration):
    if not calibration.enabled:
        return True
    includes = [region for region in calibration.regions if region.kind == 'include']
    excludes = [region for region in calibration.regions if region.kind == 'exclude']
    return (not includes or any(inside(point, r.points) for r in includes)) and not any(inside(point, r.points) for r in excludes)


class LineCounter:
    def __init__(self, calibration):
        self.calibration = calibration
        self.tracks = {}

    def observe(self, track_id, point):
        if not self.calibration.enabled:
            return []
        states = self.tracks.setdefault(track_id, {})
        crossings = []
        for line in self.calibration.lines:
            a, b = line.points
            distance = side(a, b, point) / math.hypot(b.x-a.x, b.y-a.y)
            if abs(distance) <= .005:
                continue  # Hysteresis suppresses jitter near the line.
            sign = 1 if distance > 0 else -1
            state = states.get(line.id)
            if state and sign != state['sign'] and intersects(state['point'], point, a, b):
                direction = 'negative_to_positive' if sign > 0 else 'positive_to_negative'
                if direction not in state['counted']:
                    crossings.append({'line_id': line.id, 'line_name': line.name, 'direction': direction})
                    state['counted'].add(direction)
            states[line.id] = {'point': point, 'sign': sign, 'counted': state['counted'] if state else set()}
        return crossings

    def forget(self, track_id):
        self.tracks.pop(track_id, None)
