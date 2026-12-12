# SVCAF 501(c)(3) Nonpartisan Editorial Standards & Balance Checklist

Silicon Valley Chinese Association Foundation (SVCAF) is a nonpartisan 501(c)(3) organization. Policy briefs, special projects, and voter action guides must evaluate public-safety, legal, and civic issues strictly on primary records, statutes, and measurable outcomes — without partisan stereotyping or asymmetric criticism of either conservative or liberal viewpoints.

## Mandatory Rules

1. **No One-Sided Partisan Media Foils**
   - Never name cable opinion shows, pundits, or partisan media outlets from only one side of the political spectrum (e.g., Fox News / Jesse Watters, or MSNBC / Rachel Maddow) as examples of "partisan slogans" or "emotional rhetoric."
   - Prefer primary government audits, statutes, court rulings, official agency statistics, and peer-reviewed empirical studies. If partisan commentary is ever discussed for context, both conservative and progressive viewpoints must be presented symmetrically and fairly.

2. **Symmetrical Framing of Competing Policy Arguments**
   - When evaluating policy debates (e.g., deterrence and incapacitation vs. diversion and leniency; fare enforcement vs. social equity; curfews vs. truancy intervention), steel-man both sides' legitimate concerns and state the factual limits of both approaches evenly.
   - Never single out only one side's proposal (e.g., "Three Strikes" or curfews) as "slogans" while leaving the opposing side's unverified assumptions unexamined.

3. **Respectful, Neutral Treatment of Official & Community Voices**
   - Avoid dismissive editorial qualifiers (such as "抛开情绪与口号", "党派口号式对立", "空喊重刑", "避免以偏概全", "beyond media slogans", "blanket slogans", "unconstitutional slogans") or partisan catchphrases (such as "cannot arrest their way out").
   - When requesting fuller statistical transparency (e.g., timeframes or denominators behind an agency figure), state the request neutrally and constructively.

## Pre-Publication Checklist

- [ ] Does every section rely on primary sources (audits, statutes, official datasets, peer-reviewed studies) rather than attacking cable pundits?
- [ ] If a conservative-leaning argument (deterrence, detention, enforcement, curfews, three-strikes) is critiqued, is the opposing progressive/lenient assumption evaluated with equal rigor?
- [ ] Are both Chinese and English versions free of partisan catchphrases and dismissive "slogan" language?
- [ ] Does `python3 scripts/public-safety-check.py --dir public/` pass with zero nonpartisan neutrality violations?

## Automated CI Detection

`scripts/public-safety-check.py` (executed in `.github/workflows/deploy.yml` on every PR and push to `main`) automatically enforces `check_nonpartisan_neutrality()` across `content/projects/public-safety/*.md` and the homepage Featured Special Project section in `layouts/index.html`.
