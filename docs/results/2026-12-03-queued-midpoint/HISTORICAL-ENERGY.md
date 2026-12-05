# Earlier A6000 crossover under recorded traffic

6 matched traffic blocks contributed. GPU power measurements covered 18/18 complete cell windows.

| Comparison | Target efficiency change (%) | Timely accuracy change (points) | GPU joules per timely delivery change (%) | Energy pairs |
|---|---:|---:|---:|---:|
| Fixed 1,536 versus Standard 2,048 | +7.2 [+0.9, +13.2] | +0.6 [-2.5, +3.1] | -0.4 [-0.8, +0.1] | 6 |

Brackets give paired 95% percentile intervals from resampling complete traffic blocks. Energy includes the GPU during warm-up, measurement and drain. Each timely background delivery and correct timely target counts once.

Fixed 1,536 alone was timely and correct for 12 paired offers. The corresponding Standard 2,048 outcomes included 9 completed wrong, 3 no extracted answer.

Standard 2,048 alone was timely and correct for 10 paired offers. The corresponding Fixed 1,536 outcomes included 5 completed wrong, 5 no extracted answer.

Omitting one block at a time gave target efficiency changes from +5.1% to +10.2% for Fixed 1,536 versus Standard 2,048.
