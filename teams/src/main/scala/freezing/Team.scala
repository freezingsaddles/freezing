package freezing

import scalaz.std.list.*
import scaloi.syntax.foldable.*

/** Team of athletes. */
case class Team(captain: Long, athletes: List[Athlete]):

  /** Total team points. */
  lazy val points: Double = athletes.map(_.points).sum

  /** All ids. */
  lazy val ids: Set[Long] = athletes.map(_.id).toSet + captain

  /** Number of team athletes. */
  def size: Int = athletes.size

  /** Just the player athletes. */
  def players: List[Athlete] = athletes.filterNot(_.id == captain)

  /** Number of zero pointers. */
  def zeroes: Int = athletes.count(_.zero)

  /** Construct a new team by adding an athlete to this team. */
  def +(athlete: Athlete): Team = copy(athletes = athlete :: athletes)

  /** Construct a new team by removing an athlete from this team. */
  def -(athlete: Athlete): Team = copy(athletes = athletes.filterNot(_.id == athlete.id))

  /** Compute the RMS distance of the players from the captain. */
  def locality(using zipCodes: ZipCodes): Double =
    val captainZipOpt = athletes.find(_.id == captain).flatMap(a => zipCodes.get(a.zipCode))
    val distances     = for
      player     <- players
      playerZip  <- zipCodes.get(player.zipCode)
      captainZip <- captainZipOpt
      distance    = playerZip - captainZip
      if distance < 50 // distance above 50 miles suggests bogus zip code
    yield distance
    if distances.isEmpty then 0.0 else distances.rms
  end locality
end Team
