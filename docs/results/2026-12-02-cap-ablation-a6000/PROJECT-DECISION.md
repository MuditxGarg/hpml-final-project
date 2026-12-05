# Serving budget decision

Keep the 2,048-token direct answer as the serving default. Each shorter budget missed at least one prespecified requirement.

The two A6000 allocations covered the same 162 questions and six recorded arrival excerpts. Together they produced 1,620 target offers in 42 cells and used 5.07 GPU-hours. Each candidate was compared with the 2,048-token standard on the same GPU and replayed arrivals.

| Budget | Tokens saved | Target efficiency change (95% CI) | Timely accuracy change in points (95% CI) | Whole-cell goodput change | Project selection |
|---|---:|---:|---:|---:|---|
| Cap only | 16.1% | +7.5 [-1.0, +16.9]% | -6.8 [-11.1, -2.5] | -0.2% | Missed efficiency, quality |
| Cap plus final | 15.4% | +13.2 [+4.2, +23.2]% | -2.8 [-6.8, +1.2] | +0.0% | Missed efficiency, quality |
| Midpoint cap | 5.9% | +7.2 [+1.4, +13.4]% | +0.6 [-2.2, +3.4] | +0.3% | Missed efficiency |

The 1,536-token cap delivered 242/324 correct answers on time against 240/324 for its standard baseline. It met the quality requirement. Its lower efficiency bound after accounting for the three comparisons was +1.0%, short of the +5% threshold. It is the candidate to retain for an independent replication when target-token cost matters.

For the 1,024-token policies, the short final request improved timely accuracy by 4.0 points compared with the cap alone (95% CI +0.3 to +7.7). The cap-plus-final arm delivered 225/324 timely correct answers against 234/324 for standard. Ten of its 67 triggered final requests produced a timely correct answer. The live policies sometimes generated different initial text for the same question and seed.

All 168 background checks passed. The worst interval p95 was 13.74 seconds, and the loose deadlines were 26.57 and 27.40 seconds. The server recorded zero preemptions in 42 cells. The busier-versus-quieter analysis left the effect of recent load on the benefit of capping uncertain. These results support postponing further controller tuning for this workload. [Offered-load analysis](LOAD-STRATA.md)

For selection across the three candidates, each must clear both requirements at a one-sided 98.333% confidence level. The efficiency lower bound must exceed +5%, and the timely-accuracy lower bound must reach −5 points. Each candidate must also meet its background deadlines and power checks. The two-sided 95% intervals in the table describe the individual effects. The original two-candidate study additionally reports its prespecified decisions. Target efficiency uses token-attributed GPU time. Whole-cell goodput uses observed wall time and includes background requests.

[Three-way experiment](README.md) · [Midpoint experiment](midpoint-live/README.md) · [Decision bounds](project-decision.json) · [Midpoint screen](MIDPOINT.md) · [CPU validation](validation.json) · [Final accounting](completion.json)
