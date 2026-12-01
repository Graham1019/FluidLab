#ifndef FLUIDLAB_COORDINATES
#define FLUIDLAB_COORDINATES

float3 _Min, _Max;
float _H;
int3 _Dims;

bool gridValid(float3 p)
{
    return all((asuint(p) & 0x7f800000u) != 0x7f800000u) && all(p >= _Min) && all(p <= _Max);
}

int3 gridCoord(float3 p)
{
    // Count ordinary boundary points in the final cell even at an exact integer quotient.
    if (!gridValid(p)) return int3(0,0,0);
    return min((int3)floor((p - _Min) / _H), _Dims - 1);
}

uint cellIndex(int3 c)
{
    return (uint)((c.z * _Dims.y + c.y) * _Dims.x + c.x);
}

#endif
