-- The registrations, with points per day this season and over prior seasons,
-- as the CSV the solver reads:
--
--   mysql-freezing-non-interactive --batch --raw --skip-column-names \
--     < registrations.sql > registrations.csv
--
-- RDS can't write files on the server, so SELECT ... INTO OUTFILE is out; the
-- query quotes its own fields and the client prints the lines raw.
--
-- A season's length, so far or in all, is the most days anyone rode in it. The
-- prior team is the competition team the rider rode for last season, if any.
-- Friends, including riders who said they won't play after all, are left out.
select 'athlete_id,first_name,last_name,email,discord,zip_code,captain,daily_points,prior_daily_points,prior_team';

select concat_ws(',',
  R.athlete_id,
  concat('"', replace(R.first_name, '"', '""'), '"'),
  concat('"', replace(R.last_name, '"', '""'), '"'),
  concat('"', replace(R.email, '"', '""'), '"'),
  concat('"', replace(coalesce(A.discord_username, ''), '"', '""'), '"'),
  concat('"', replace(R.zip_code, '"', '""'), '"'),
  if(R.team_captain, 'yes', 'no'),
  coalesce(round(C.points / N.days, 3), 0),
  coalesce(round(P.points / P.days, 3), ''),
  coalesce(T.team_id, '')
)
from registrations R
left join athletes A on A.id = R.athlete_id
left join (
  select athlete_id, sum(points) as points
  from daily_scores
  group by athlete_id
) C on C.athlete_id = R.athlete_id
cross join (
  select max(days) as days
  from (select count(*) as days from daily_scores group by athlete_id) D
) N
left join (
  select S.athlete_id, sum(S.points) as points, sum(L.days) as days
  from athlete_seasons S
  join (
    select year, max(days) as days from athlete_seasons group by year
  ) L on L.year = S.year
  group by S.athlete_id
) P on P.athlete_id = R.athlete_id
left join athlete_seasons T
  on T.athlete_id = R.athlete_id
  and T.year = (select max(year) from athlete_seasons)
  and T.team_rank is not null
where not coalesce(A.friend, false)
order by R.registered_at;
