"""Independent camera-space ray/sphere and Beer–Lambert acceptance oracle (meters)."""
import math
from .fluid import add, dot, norm, scale, sub


def ray_for_pixel(x, y, width, height, vertical_fov):
    # Camera local coordinates: +z forward; origin bottom left, pixel centers.
    t=math.tan(math.radians(vertical_fov)*.5)
    raw=((2*(x+.5)/width-1)*width/height*t,(2*(y+.5)/height-1)*t,1.)
    return scale(raw,1/norm(raw))


def interval(center, radius, direction):
    along=dot(center,direction)
    discriminant=radius*radius-dot(center,center)+along*along
    if discriminant <= 0:
        return None
    reach=math.sqrt(discriminant)
    near, far=max(0.,along-reach),along+reach
    return (near,far) if far>near else None


def intersect_water(balls, ray, scene_z=math.inf, *, ignore_occlusion=False):
    nearest=math.inf
    thickness=0.
    normal=None
    for center, radius in balls:
        hit=interval(center,radius,ray)
        if not hit:
            continue
        front,back=hit
        limit=math.inf if ignore_occlusion else scene_z/ray[2]
        visible=max(0.,min(back,limit)-front)
        if visible>0.:
            thickness += visible
            if front < nearest:
                nearest=front
                normal=scale(sub(scale(ray,front),center),1/radius)
    return nearest*ray[2],thickness,normal


def transmission(sigma,thickness):
    return math.exp(-sigma*thickness)
