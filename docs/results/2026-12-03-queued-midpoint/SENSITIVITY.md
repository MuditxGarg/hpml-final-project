# Block sensitivity, timely outcomes and whole-GPU energy

9 matched traffic blocks contributed. GPU power measurements covered 45/45 complete cell windows.

| Comparison | Target efficiency change (%) | Timely accuracy change (points) | GPU joules per timely delivery change (%) | Energy pairs |
|---|---:|---:|---:|---:|
| Fixed 1,536 versus Standard 2,048 | +12.2 [+6.7, +18.4] | +0.9 [-1.4, +3.5] | -7.3 [-9.7, -5.0] | 9 |
| Queue-aware versus Load-blind | -5.9 [-12.0, +1.1] | -2.1 [-3.5, -0.2] | +0.6 [-1.6, +3.0] | 9 |

Brackets give paired 95% percentile intervals from resampling complete traffic blocks. Energy includes the GPU during warm-up, measurement and drain. Each timely background delivery and correct timely target counts once.

Fixed 1,536 alone was timely and correct for 20 paired offers. The corresponding Standard 2,048 outcomes included 11 completed wrong, 9 correct after deadline.

Standard 2,048 alone was timely and correct for 16 paired offers. The corresponding Fixed 1,536 outcomes included 10 completed wrong, 4 correct after deadline, 2 no extracted answer.

Omitting one block at a time gave target efficiency changes from +10.2% to +13.9% for Fixed 1,536 versus Standard 2,048.

Queue-aware alone was timely and correct for 12 paired offers. The corresponding Load-blind outcomes included 8 completed wrong, 4 correct after deadline.

Load-blind alone was timely and correct for 21 paired offers. The corresponding Queue-aware outcomes included 15 completed wrong, 5 correct after deadline, 1 no extracted answer.

Omitting one block at a time gave target efficiency changes from -7.8% to -4.0% for Queue-aware versus Load-blind.
