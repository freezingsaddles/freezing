package freezing

import org.scalatest.freespec.AnyFreeSpec
import org.scalatest.matchers.should.Matchers
import scalaz.std.list.*

class FreezingTest extends AnyFreeSpec with Matchers:
  "Assignment" - {
    // Two neighbourhoods twenty miles apart, each with a captain and three riders of its own.
    given ZipCodes =
      Map(
        "north" -> ZipCode("north", 39.0, -77.0),
        "south" -> ZipCode("south", 38.7, -77.0),
      )

    def rider(id: Long, zip: String, points: Double, captain: Boolean = false, team: Option[Long] = None)(using Args) =
      Athlete(id, s"Rider $id", "@", "#", zip, captain, points, None, team)

    def teamOf(assignment: Assignment, id: Long): Long =
      assignment.teams.find(_.ids(id)).get.captain

    def spread(assignment: Assignment): Double =
      assignment.teams.map(t => Math.abs(t.points - assignment.points) / assignment.points).max

    "should keep riders near their captains when the points allow" in {
      given Args       = Args(minTeamSize = 4, radius = 0)
      given Polarities = (Nil, Nil)
      val athletes     = List(
        rider(1, "north", 10, captain = true),
        rider(2, "south", 10, captain = true),
        rider(3, "north", 12),
        rider(4, "north", 8),
        rider(5, "north", 10),
        rider(6, "south", 11),
        rider(7, "south", 9),
        rider(8, "south", 10),
      )
      val assignment   = allocate(athletes)

      assignment.teams should have size 2
      List(3L, 4L, 5L).map(teamOf(assignment, _)).distinct shouldBe List(1L)
      List(6L, 7L, 8L).map(teamOf(assignment, _)).distinct shouldBe List(2L)
    }

    "should give up locality to keep the points within the tolerance" in {
      given Args       = Args(minTeamSize = 4)
      given Polarities = (Nil, Nil)
      val athletes     = List(
        rider(1, "north", 10, captain = true),
        rider(2, "south", 10, captain = true),
        rider(3, "north", 30),
        rider(4, "north", 30),
        rider(5, "north", 10),
        rider(6, "south", 10),
        rider(7, "south", 10),
        rider(8, "south", 10),
      )
      val assignment   = allocate(athletes)

      spread(assignment) should be <= 0.02
      teamOf(assignment, 3) should not be teamOf(assignment, 4)
    }

    "should never put antagonists together" in {
      given Args       = Args(minTeamSize = 3)
      given Polarities = (List(Set(3L, 5L)), Nil)
      val athletes     = List(
        rider(1, "north", 10, captain = true),
        rider(2, "south", 10, captain = true),
        rider(3, "north", 10),
        rider(4, "south", 10),
        rider(5, "north", 10),
        rider(6, "south", 10),
      )
      val assignment   = allocate(athletes)

      assignment.teams should have size 2
      teamOf(assignment, 3) should not be teamOf(assignment, 5)
      spread(assignment) should be <= 0.02
    }

    "should keep couples together" in {
      given Args       = Args(minTeamSize = 3)
      given Polarities = (Nil, List(Set(3L, 6L)))
      val athletes     = List(
        rider(1, "north", 10, captain = true),
        rider(2, "south", 10, captain = true),
        rider(3, "north", 10),
        rider(4, "north", 10),
        rider(5, "south", 10),
        rider(6, "south", 10),
      )
      val assignment   = allocate(athletes)

      assignment.teams should have size 2
      teamOf(assignment, 3) shouldBe teamOf(assignment, 6)
      spread(assignment) should be <= 0.02
    }

    "should part last season's teammates" in {
      given Args       = Args(minTeamSize = 3)
      given Polarities = (Nil, Nil)
      val athletes     = List(
        rider(1, "north", 10, captain = true),
        rider(2, "north", 10, captain = true),
        rider(3, "north", 10, team = Some(99)),
        rider(4, "north", 10, team = Some(99)),
        rider(5, "north", 10, team = Some(99)),
        rider(6, "north", 10, team = Some(99)),
      )
      val assignment   = allocate(athletes)

      assignment.teams.map(t => Optimiser.reunions(t.athletes)) shouldBe List(1, 1)
    }

    "should part last season's teammates across the radius but not beyond it" in {
      given Polarities                       = (Nil, Nil)
      def assign(radius: Double): Assignment =
        given Args = Args(minTeamSize = 3, radius = radius)
        allocate(
          List(
            rider(1, "north", 10, captain = true),
            rider(2, "south", 10, captain = true),
            rider(3, "north", 10, team = Some(99)),
            rider(4, "north", 10, team = Some(99)),
            rider(5, "south", 10),
            rider(6, "south", 10),
          )
        )
      end assign
      val (near, far)                        = (assign(25), assign(0))

      teamOf(near, 3) should not be teamOf(near, 4)
      teamOf(far, 3) shouldBe teamOf(far, 4)
    }

    "should take a captain who registered after the teams filled" in {
      given Args       = Args(minTeamSize = 3)
      given Polarities = (Nil, Nil)
      val athletes     = List(
        rider(1, "north", 10, captain = true),
        rider(3, "north", 10),
        rider(4, "north", 10),
        rider(5, "south", 10),
        rider(6, "south", 10),
        rider(7, "south", 10),
        rider(2, "south", 10, captain = true),
      )
      val assignment   = allocate(athletes)

      assignment.teams.map(_.captain).toSet shouldBe Set(1L, 2L)
      assignment.teams.map(_.size) shouldBe List(3, 3)
      assignment.stragglers.map(_.id) shouldBe List(7L)
    }

    "should give the same assignment for the same seed" in {
      given Args       = Args(minTeamSize = 2, seed = 42)
      given Polarities = (Nil, Nil)
      val athletes     = (1 to 12).toList.map: i =>
        rider(i, if i % 2 == 0 then "north" else "south", 5.0 + i, captain = i <= 3)

      allocate(athletes).teams.map(_.ids) shouldBe allocate(athletes).teams.map(_.ids)
    }
  }
  "Freezing Teams" - {
    "should math" in {
      9.0.sqrt shouldBe 3.0
      3.0 ^ 3 shouldBe 27.0
      List(1.0, 2.0, 3.0).rms shouldBe (14.0 / 3).sqrt
      List(1.0, 2.0, 3.0).rootMean shouldBe (6.0 / 3).sqrt
      1.floorDiv(2) shouldBe 0
      2.floorDiv(2) shouldBe 1
      1.ceilDiv(2) shouldBe 1
      2.ceilDiv(2) shouldBe 1
    }

    "should preclude antagonists" in {
      (List(Set(1L, 2L), Set(1L, 3L)), Nil).precludes(Set(2L, 3L)) shouldBe false
      (List(Set(1L, 2L), Set(1L, 3L)), Nil).precludes(Set(1L, 2L)) shouldBe true
    }

    "should read the registrations export" in {
      given Args            = Args(priorWeight = 0.25)
      val file              = java.io.File.createTempFile("registrations", ".csv")
      file.deleteOnExit()
      java.nio.file.Files.writeString(
        file.toPath,
        """athlete_id,first_name,last_name,email,discord,zip_code,captain,daily_points,prior_daily_points,prior_team
          |101,"Chris","O""Brien, Jr","c@example.org","chrisb","20009",yes,40.0,80.0,1343049
          |202,"Kris","Kristey","k@example.org","","20912",no,0,,
          |""".stripMargin
      )
      val List(chris, kris) = file.readCsvWithHeader.get.toAthletes

      chris.name shouldBe "Chris O\"Brien, Jr"
      chris.discord shouldBe "chrisb"
      chris.possibleCaptain shouldBe true
      chris.points shouldBe 50.0
      chris.priorTeam shouldBe Some(1343049L)
      kris.priorDailyPoints shouldBe None
      kris.priorTeam shouldBe None
      kris.zero shouldBe true
      kris.willingCaptain shouldBe false
    }
  }
end FreezingTest
