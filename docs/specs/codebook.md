# Codebook

## Panel

| Item | Value |
| --- | --- |
| Main layout | 16 horizontal × 4 vertical elements, half-wavelength spacing |
| Other layouts | 8 × 8 (control) and 32 × 2 |
| Height, downtilt | 10 m, 20° |
| Axes | $`x`$ along the road, $`y`$ from the panel towards the road, $`z`$ up |

With a downtilt $`\tau`$, a unit vector $`(x, y, z)`$ from the panel has the panel coordinates:

```math
u_h = x, \qquad u_v = y\sin\tau + z\cos\tau
```

## Beam ID to direction

For $`M_h`$ columns and $`M_v`$ rows of beams, beam ID $`b`$ from 0 to 63 has column $`n = b \bmod M_h`$ and row $`m = \lfloor b / M_h \rfloor`$:

```math
u_h(n) = \frac{2n - M_h + 1}{M_h}, \qquad u_v(m) = \frac{M_v - 1 - 2m}{M_v}
```

For 16 × 4:

| Row | Beam IDs | $`u_v`$ | Use on this road |
| ---: | --- | ---: | --- |
| 0 | 0 to 15 | +0.75 | Above the road |
| 1 | 16 to 31 | +0.25 | **Road users at 25 to 200 m** |
| 2 | 32 to 47 | −0.25 | Close to the site |
| 3 | 48 to 63 | −0.75 | Ground below the site |

Neighbouring IDs in a row are neighbours in azimuth. Beam 16 points to $`u_h`$ = −0.94 and beam 31 to +0.94.

**Consequence:** a road user is served by row 1, so about 16 of the 64 IDs matter, and only 8 of them (20 to 27) within ±30°. Top-K accuracy must therefore be compared with a random choice among 16 beams, not 64.

## Gain

The gain relative to the peak is the product of the two directions:

```math
g_b = D_{M_h}\!\left(u_h - u_h(n)\right) D_{M_v}\!\left(u_v - u_v(m)\right),
\qquad
D_M(\Delta u) = \left(\frac{\sin(M\pi\Delta u/2)}{M\sin(\pi\Delta u/2)}\right)^2
```

Peak array gain is 18.1 dB plus 5 dBi per element. The element pattern is flat in v1.0.

## Wide beams

Eight wide beams use 8 × 1 elements. Wide beam $`k`$ points to $`u_h`$ = $`(2k-7)/8`$ and covers columns $`2k`$ and $`2k+1`$ in all four rows, which are 8 narrow beams. Its gain is 9 dB lower, at the same total transmit power.

## Tests

The user is at $`(x, 100)`$ m with a height of 1.5 m, in NLOS, without scatterers or shadowing:

| $`x`$ | $`u_h`$ | $`u_v`$ | Best beam ID | SINR |
| ---: | ---: | ---: | ---: | ---: |
| −50 m | −0.4459 | 0.2338 | 20 | 6.4 dB |
| −20 m | −0.1954 | 0.2562 | 22 | 7.8 dB |
| 0 m | 0 | 0.261 | 23 and 24, equal | 4.2 dB |
| 20 m | 0.1954 | 0.2562 | 25 | 7.8 dB |
| 50 m | 0.4459 | 0.2338 | 27 | 6.4 dB |

Tolerance: 0.05 dB.
