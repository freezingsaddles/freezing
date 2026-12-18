package org.freezingsaddles.registration

import com.augustnagro.magnum.*
import java.nio.charset.StandardCharsets.UTF_8

class AllocationTest extends munit.FunSuite:
  import FormCsvTest.mail

  private val ds = TestDb("allocation")

  override def beforeEach(context: BeforeEach): Unit =
    transact(ds)(sql"delete from team_allocations".update.run())

  private def aws(bytes: Array[Byte]) = new Aws:
    def readObject(bucket: String, key: String): Array[Byte] = bytes
    def readParameter(name: String): String                  = ???

  private val secret = Some("open-sesame")

  private val sheet =
    """Team,Strava ID,Name,Email,Captain
      |1,12345678,Ann Rider,ann@example.com,Yes
      |1,87654321,Bo Spoke,bo@example.com,
      |2,1234567,Cy Typo,cy@example.com,Yes
      |,55555555,No Team,nt@example.com,
      |""".stripMargin

  private def rows: Vector[TeamAllocation] = transact(ds):
    sql"select * from team_allocations order by athlete_id".query[TeamAllocation].run()

  test("the allocation's header is told apart from the form's"):
    assert(AllocationCsv.matches(sheet.getBytes(UTF_8)))
    assert(!AllocationCsv.matches(FormCsvTest.exported.getBytes(UTF_8)))

  test("each rider gets their team and captaincy; typos are named, not stored"):
    val raw = mail("teams.csv", "text/csv", sheet)
    assertEquals(
      Handler.handle(aws(raw), "b", "k", ds, secret),
      Right(
        "teams.csv: allocated 2 riders to 1 teams with 1 captains, unknown athletes 1234567, " +
          "skipped row 5: no team number in ''"
      ),
    )
    assertEquals(
      rows,
      Vector(TeamAllocation(12345678L, 1, true), TeamAllocation(87654321L, 1, false)),
    )

  test("a second sheet replaces the first"):
    Handler.handle(aws(mail("teams.csv", "text/csv", sheet)), "b", "k", ds, secret)
    val swapped = "Team,Strava ID,Name,Email,Captain\n2,87654321,Bo Spoke,bo@example.com,Yes\n"
    Handler.handle(aws(mail("teams.csv", "text/csv", swapped)), "b", "k", ds, secret)
    assertEquals(rows, Vector(TeamAllocation(87654321L, 2, true)))

  test("a sheet with no rider in it is refused, and the allocation kept"):
    Handler.handle(aws(mail("teams.csv", "text/csv", sheet)), "b", "k", ds, secret)
    val empty = "Team,Strava ID,Name,Email,Captain\nx,,,,\n"
    assertEquals(
      Handler.handle(aws(mail("teams.csv", "text/csv", empty)), "b", "k", ds, secret),
      Left("teams.csv: no rider allocated, skipped row 2: no team number in 'x'"),
    )
    assertEquals(rows.size, 2)
end AllocationTest
