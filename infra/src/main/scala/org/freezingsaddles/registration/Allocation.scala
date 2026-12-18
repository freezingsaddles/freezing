package org.freezingsaddles.registration

import com.augustnagro.magnum.*
import java.nio.charset.StandardCharsets.UTF_8

/** A `team_allocations` row: the team a rider was allocated to, and whether they captain it. */
@SqlName("team_allocations")
@Table(MySqlDbType, SqlNameMapper.CamelToSnakeCase)
case class TeamAllocation(@Id athleteId: Long, teamNumber: Int, captain: Boolean) derives DbCodec

/** The team allocation spreadsheet: a row per rider with their team's number, their Strava id and
  * whether they captain it. Its name and e-mail columns are not kept; the registration has them.
  */
object AllocationCsv:
  /** Whether the header is the allocation's rather than the registration form's. */
  def matches(bytes: Array[Byte]): Boolean =
    header(bytes).exists(h => Set("team", "strava id", "captain").subsetOf(h.toSet))

  private def header(bytes: Array[Byte]): Option[List[String]] =
    Csv.parse(text(bytes)).headOption.map(_.map(normalise))

  private def text(bytes: Array[Byte]) = String(bytes, UTF_8).stripPrefix("\uFEFF")

  /** The rows that could be read, and a reason for each that could not, by its line in the file. */
  def parse(bytes: Array[Byte]): Either[String, (List[TeamAllocation], List[String])] =
    Csv.parse(text(bytes)) match
      case Nil             => Left("empty file")
      case header :: lines =>
        val columns              = header.map(normalise).zipWithIndex.toMap
        def column(name: String) = columns.get(name).toRight(s"no $name column")
        for
          team    <- column("team")
          strava  <- column("strava id")
          captain <- column("captain")
        yield
          val read = lines.zipWithIndex
            .filterNot((cells, _) => cells.forall(_.isBlank))
            .map: (cells, i) =>
              def at(c: Int) = cells.lift(c).getOrElse("").trim
              val row        =
                for
                  number <- at(team)
                              .filter(_.isDigit)
                              .toIntOption
                              .filter(_ > 0)
                              .toRight(s"no team number in '${at(team)}'")
                  id     <- Submission.stravaId(at(strava)).toRight("no Strava id")
                yield TeamAllocation(id, number, at(captain).equalsIgnoreCase("yes"))
              row.left.map(reason => s"row ${i + 2}: $reason")
          (
            read.collect:
              case Right(r) => r,
            read.collect:
              case Left(e) => e,
          )
        end for

  private def normalise(header: String): String =
    header.trim.replaceAll("\\s+", " ").toLowerCase
end AllocationCsv

/** What one allocation did: how many riders, captains and teams it placed, and the ids that no
  * athlete has, which are left out.
  */
case class Allocated(riders: Int, captains: Int, teams: Int, unknown: List[Long]):
  def summary: String =
    s"allocated $riders riders to $teams teams with $captains captains" +
      (if unknown.isEmpty then "" else s", unknown athletes ${unknown.mkString(" ")}")

object Allocations:
  private val repo     = Repo[TeamAllocation, TeamAllocation, Long]
  private val athletes = ImmutableRepo[Athlete, Long]

  /** Replaces the whole allocation with this one: each sheet mailed in is the allocation as it
    * stands, so a rider it leaves out is no longer on a team. An id no athlete has is a typo, and
    * is left out. A rider listed twice keeps their last row.
    */
  def replace(rows: List[TeamAllocation])(using DbTx): Allocated =
    val (known, unknown) = rows.reverse
      .distinctBy(_.athleteId)
      .reverse
      .partition(r => athletes.existsById(r.athleteId))
    sql"delete from team_allocations".update.run()
    repo.insertAll(known)
    Allocated(
      known.size,
      known.count(_.captain),
      known.map(_.teamNumber).distinct.size,
      unknown.map(_.athleteId),
    )
  end replace
end Allocations
