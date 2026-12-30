-- Copyright (C) 2026 phaedra042
-- SPDX-License-Identifier: GPL-3.0-or-later
-- One day of life in every town on Earth, in one statement.
WITH c AS (
  SELECT p.id, p.pop, p.food, p.wood, p.guard, p.works, p.walls, p.timber, p.metal, p.making, p.horses, p.feed, p.owner IS NOT NULL AS ours,
         p.pop * 0.6 AS hands, p.pop + p.guard AS need, t.farm, t.wild,
         p.work_farm / 10.0 AS wf, p.work_feed / 10.0 AS wh, p.work_wood / 10.0 AS ws, p.work_craft / 10.0 AS wc, p.work_build / 10.0 AS wb,
         p.work_study / 10.0 AS wr, p.knows | %(everybody)s AS knows, p.study, p.studied,
         (%(farms)s::int[])[c.terrain + 1] AS farms, %(crew)s::float8 AS crew, %(first)s::float8 AS first, p.pasture,
         greatest(0.15, 1 + least(0.85, abs(c.lat) / 60.0) * sign(c.lat)
                          * sin(2 * pi() * (%(day)s - 80) / 360.0)) AS season
    FROM place p JOIN cell c USING (id) JOIN terrain t ON t.id = c.terrain
), w AS (                                       -- free towns muddle along; a steward runs proper farms
  SELECT *, CASE WHEN ours THEN least(hands * (wf + wh), farms * crew) ELSE hands * (wf + wh) END AS crews FROM c
), y AS (
  SELECT *, CASE WHEN ours THEN floor(crews / crew) * crew + (crews - floor(crews / crew) * crew)
                   * CASE WHEN crews - floor(crews / crew) * crew < 1 THEN 0
                          ELSE first + (1 - first) * (crews - floor(crews / crew) * crew - 1) / greatest(crew - 1, 1) END
                 ELSE crews END * farm * 0.9 * season
           * CASE WHEN ours THEN 1 + %(farming_gain)s * length(replace((knows & %(farming)s)::bit(32)::text, '0', '')) ELSE 1 END AS grown,
         CASE WHEN ours AND wf + wh > 0 THEN wh / (wf + wh) ELSE 0 END AS share,
         CASE WHEN ours AND pasture AND %(winter)s > 0 THEN %(hardy)s ELSE 0 END AS hardy,       -- so many will live when the feed is gone
         CASE WHEN NOT ours OR pasture AND season >= %(grass)s THEN 0
              WHEN pasture THEN horses * %(eats)s * (1 - %(winter)s)         -- the grass, and the rest from the store
              ELSE horses * %(eats)s END AS fodder
    FROM w
), d AS (
  SELECT *, grown * (1 - share) + least(pop, 160) * 0.5 * wild * greatest(0.45, season) AS made,
         feed * 0.995 + grown * share * %(feed)s AS hay,
         greatest(0, least(hands * ws * timber, pop * %(kept)s - wood)) AS cut,
         CASE WHEN knows & (%(needs)s::int[])[making + 1] <> (%(needs)s::int[])[making + 1] THEN 0 ELSE
         least(hands * wc / (%(labour)s::float8[])[making + 1],
               CASE WHEN (%(wood)s::float8[])[making + 1] > 0 THEN wood / (%(wood)s::float8[])[making + 1] ELSE 1e9 END,
               CASE WHEN (%(metal)s::float8[])[making + 1] > 0 THEN metal / (%(metal)s::float8[])[making + 1] ELSE 1e9 END) END AS forged
    FROM y
), e AS (
  SELECT *, food + made - need AS rest, works + hands * wb AS done, greatest(0, wood - forged * (%(wood)s::float8[])[making + 1]) + cut AS timbers FROM d
), f AS (
  SELECT *, done >= 1500 * (walls + 1) AND walls < 9 AND timbers >= %(wall)s * (walls + 1) AS raised FROM e
)
UPDATE place p SET
  food  = CASE WHEN rest <= 0 THEN 0 WHEN rest > need * 150 THEN rest - (rest - need * 150) * 0.03 ELSE rest END,
  pop   = CASE WHEN rest < 0 THEN greatest(0, f.pop + rest / greatest(need, 1) * 0.04 * f.pop)
               WHEN rest > need * 30 AND f.pop < 1500 THEN f.pop * 1.0004 ELSE f.pop END,
  hungry = CASE WHEN rest < 0 THEN p.hungry + 1 ELSE 0 END,
  feed  = greatest(0, hay - fodder),
  horses = CASE WHEN NOT ours THEN f.horses
                WHEN hay < fodder THEN greatest(least(f.horses, hardy), f.horses * (1 - 0.04 * (1 - hay / fodder)))
                WHEN f.horses >= 2 THEN f.horses * (1 + %(breed)s * CASE WHEN f.knows & %(breeding)s > 0 THEN %(breeding_gain)s ELSE 1 END / 360.0) ELSE f.horses END,
  studied = CASE WHEN ours AND f.study >= 0 AND wr > 0 THEN
              f.studied[:f.study] || (f.studied[f.study + 1] + hands * wr) || f.studied[f.study + 2:] ELSE p.studied END,
  arms    = p.arms    + CASE f.making WHEN 0 THEN forged ELSE 0 END,
  bows    = p.bows    + CASE f.making WHEN 1 THEN forged ELSE 0 END,
  shields = p.shields + CASE f.making WHEN 2 THEN forged ELSE 0 END,
  medium  = p.medium  + CASE f.making WHEN 3 THEN forged ELSE 0 END,
  heavy   = p.heavy   + CASE f.making WHEN 4 THEN forged ELSE 0 END,
  metal   = greatest(0, f.metal - forged * (%(metal)s::float8[])[f.making + 1]),
  wood  = timbers - CASE WHEN raised THEN %(wall)s * (f.walls + 1) ELSE 0 END,
  walls = f.walls + CASE WHEN raised THEN 1 ELSE 0 END,
  works = CASE WHEN raised THEN 0 ELSE least(done, 1500 * (f.walls + 1)) END
FROM f WHERE p.id = f.id
