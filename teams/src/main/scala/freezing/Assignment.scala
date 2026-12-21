package freezing

import scalaz.std.anyVal.*
import scalaz.std.list.*
import scalaz.std.string.*
import scalaz.syntax.foldable.*
import scalaz.syntax.std.boolean.*

/** Assignment of athletes among a set of teams. */
case class Assignment(
  size: Int,      // target team size
  points: Double, // target team points
  teams: List[Team],
  stragglers: List[Athlete],
):

  /** The weakest team with smaller than the target team size. */
  def weakest: Team = teams.filter(_.size < size).minBy(_.points)

  /** The smallest team, for accepting zeroes. */
  def smallest: Team = teams.minBy(_.size)

  /** Measure of locality of the teams. RMS of the deviation from captain's location. */
  def locality(using zipCodes: ZipCodes): Double = teams.map(_.locality).rms

  /** Standard deviation of this assignment from the ideal team distribution. */
  def standardDeviation: Double = teams.map(_.points - points).rms

  /** Construct a new assignment by adding an athlete to the appropriate team. */
  def +:(athlete: Athlete)(using polarities: Polarities): Assignment =
    val coupleTeam = polarities.couples.find(_(athlete.id)).flatMap(couple => teams.find(_.ids.exists(couple)))
    this + (coupleTeam.getOrElse(athlete.zero ? smallest | weakest) + athlete)

  /** Construct a new assignment by replacing one team with an alternate. */
  def +(team: Team): Assignment = copy(teams = team :: teams.filterNot(_.captain == team.captain))

  /** Return rows of the team assignments and stragglers. */
  def asRows: List[List[String]] =
    val rows  = for
      (team, index) <- teams.zipWithIndex
      athlete       <- team.athletes.sortBy(_.id != team.captain)
      captain        = (athlete.id == team.captain) ?? "Yes"
    yield (1 + index).toString :: athlete.id.toString :: athlete.name :: athlete.discord :: athlete.email :: captain :: Nil
    val dregs = stragglers.map: athlete =>
      "" :: athlete.id.toString :: athlete.name :: athlete.discord :: athlete.email :: "" :: Nil
    rows ++ dregs

  /** Return roms of the map output. */
  def mapRows(using zipCodes: ZipCodes): List[List[String]] =
    for
      team     <- teams
      captain  <- team.athletes.find(a => a.id == team.captain).toList
      athlete  <- team.athletes
      zip      <- zipCodes.get(athlete.zipCode)
      r         = Math.random * Math.PI * 2
      d         = Math.random * .005 // small random to avoid pin overlap
      latitude  = zip.latitude + Math.sin(r) * d
      longitude = zip.longitude + Math.cos(r) * d
    yield captain.name.replaceAll("(\\S)\\S*$", "$1") :: latitude.toString :: longitude.toString :: Nil
end Assignment

object Assignment:
  final val Headers    = "Team" :: "Strava ID" :: "Name" :: "Discord" :: "Email" :: "Captain" :: Nil
  final val MapHeaders = "Captain" :: "Latitude" :: "Longitude" :: Nil
end Assignment
