package freezing

import scalaz.std.list.*
import scalaz.std.map.*
import scalaz.std.option.*
import scalaz.syntax.traverse.*
import scaloi.misc.Monoids.*
import scaloi.misc.TryInstances.*
import scaloi.syntax.foldable.*
import scaloi.syntax.option.*

import scala.util.Try

/** Main entry point into generating freezing team assignments.
  */
@main def main(args: String*): Unit = attempt(args).get

def attempt(args: Seq[String]): Try[Unit] = for
  args      <- Args(args) <@~* Fatality("Syntax error")
  given Args = args

  zipRows       <- args.zipCodesCsv.traverse(_.readCsvWithHeader)
  given ZipCodes = zipRows.foldZ(_.toZipCodes)

  antagonistRows <- args.antagonistsCsv.traverse(_.readCsvWithHeader)
  antagonists     = antagonistRows.foldZ(_.toListSetLong)

  protagonistRows <- args.couplesCsv.traverse(_.readCsvWithHeader)
  couples          = protagonistRows.foldZ(_.toListSetLong)

  given Polarities = (antagonists, couples)

  registrationRows <- args.registrationsCsv.readCsvWithHeader
  registrants       = registrationRows.toAthletes.distinctBy(_.id)

  assignment = allocate(registrants)

  _ <- args.outputCsv.writeRows(assignment.asRows, Assignment.Headers)

  _ <- args.outputMap.traverse(_.writeRows(assignment.mapRows, Assignment.MapHeaders))
yield
  println(s"Seed ${args.seed}")
  val worst = assignment.teams.map(t => Math.abs(t.points - assignment.points) / assignment.points).max
  println(
    f"Wrote ${args.outputCsv}: every team within ${worst * 100}%.1f%% of the target points, " +
      f"players ${assignment.teams.map(_.locality).average}%.1fmi from their captains, " +
      s"${assignment.teams.map(t => Optimiser.reunions(t.athletes)).sum} pairs of last season's teammates reunited"
  )
  for (team, index) <- assignment.teams.zipWithIndex do
    val off = (team.points - assignment.points) / assignment.points * 100
    println(
      f"${index + 1}%3d: $off%+5.1f%% points, ${team.locality}%4.1fmi, ${team.zeroes} without points, " +
        s"${Optimiser.reunions(team.athletes)} reunions"
    )
  for team <- assignment.teams if summon[Polarities].precludes(team.ids) do
    println(s"Antagonists share the team of ${team.captain}: there was no way to part them")
end attempt

def allocate(
  registrants: List[Athlete]
)(using args: Args, polarities: Polarities, zipCodes: ZipCodes): Assignment =
  // We will discard all non-riders except those needed to make the team sizes even
  val riderCount = registrants.count(_.nonZero) // Folks have ridden this year
  val teamCount  = registrants.count(_.possibleCaptain).min(riderCount / args.minTeamSize)
  if teamCount == 0 then throw Fatality("Not enough riders who have ridden and are willing to captain")
  val teamSize   = (riderCount).min(registrants.size) / (teamCount)

  // Take the captains first, so a late-registering captain isn't left waiting, then players in registration order
  // as long as they have some points by now
  val captains              = registrants.filter(_.possibleCaptain).take(teamCount)
  val (players, stragglers) =
    registrants.filterNot(captains.contains).sortBy(_.zero).splitAt(teamCount * (teamSize - 1))
  val athletes              = captains ++ players

  val points = athletes.foldMap(_.points) / teamCount
  println(s"$teamCount teams, $teamSize athletes per team, target team points: $points")
  if stragglers.nonEmpty then println(s"${stragglers.size} stragglers, ${stragglers.count(_.zero)} with no points")

  // Form initial teams from just the captains
  val captainTeams      = captains.map(captain => Team(captain.id, captain :: Nil))
  val captainAssignment = Assignment(teamSize, points, captainTeams, stragglers)

  val (zeroes, heroes) = players.partition(_.zero)

  // Allocate zeroes evenly across the teams
  val zeroAssignment = zeroes.foldRight(captainAssignment)(_ +: _)

  // Allocate heroes across the teams, strongest player to the weakest team
  val initialAssignment = heroes.sortBy(_.points).foldRight(zeroAssignment)(_ +: _)

  Optimiser.optimise(initialAssignment)
end allocate
