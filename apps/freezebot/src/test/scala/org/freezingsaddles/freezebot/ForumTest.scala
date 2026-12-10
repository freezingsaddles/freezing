package org.freezingsaddles.freezebot

import java.time.{Instant, LocalDate, MonthDay, ZoneId}

class ForumTest extends munit.FunSuite:
  private val names = Set("bingo")

  test("a title is a date, a head and a qualifier"):
    assertEquals(
      Forum.parseTitle("March 29 - Sign (w/pic of bike)"),
      Forum.Title(Some(MonthDay.of(3, 29)), List("sign"), List("bike")),
    )
    assertEquals(
      Forum.parseTitle("March 22 - Synagogue"),
      Forum.Title(Some(MonthDay.of(3, 22)), List("synagogue"), Nil),
    )
    assertEquals(
      Forum.parseTitle("Mar 24th – Flag (military)"),
      Forum.Title(Some(MonthDay.of(3, 24)), List("flag"), List("military")),
    )
    assertEquals(
      Forum.parseTitle("Bonus: Bike Shop"),
      Forum.Title(None, List("bonus", "bike", "shop"), Nil),
    )
    assertEquals(Forum.parseTitle("Signs"), Forum.Title(None, List("sign"), Nil))

  test("the key is what follows the tag, up to punctuation"):
    assertEquals(Forum.key("#bingo bike sign - finally found one", names), Some("bike sign"))
    assertEquals(Forum.key("Cold today. #Bingo synagogue!", names), Some("synagogue"))
    assertEquals(Forum.key("plog #bingo #scavhunt", names), None)
    assertEquals(Forum.key("#bingo", names), None)
    assertEquals(Forum.key("#bingo\nflag", names), None)
    assertEquals(Forum.key("AM Commute, #bingo (sign/park), #socks", names), Some("sign/park"))
    assertEquals(Forum.key("#bingoish sign", names), None)

  private val posts = List(
    "synagogue" -> Forum.parseTitle("March 22 - Synagogue"),
    "sign"      -> Forum.parseTitle("March 29 - Sign (w/pic of bike)"),
    "military"  -> Forum.parseTitle("March 24 - Flag (military)"),
    "state"     -> Forum.parseTitle("March 25 - Flag (state)"),
    "bikeshop"  -> Forum.parseTitle("March 26 - Bike shop"),
  )
  private val jan   = LocalDate.of(2026, 1, 5)

  test("a head word picks the post; the qualifier and the date break ties"):
    assertEquals(Forum.choose("bike sign", jan, posts), Right("sign"))
    assertEquals(Forum.choose("sign", jan, posts), Right("sign"))
    assertEquals(Forum.choose("bike shop", jan, posts), Right("bikeshop"))
    assertEquals(Forum.choose("military flag", jan, posts), Right("military"))
    assertEquals(Forum.choose("flag", LocalDate.of(2026, 3, 25), posts), Right("state"))
    assertEquals(Forum.choose("synagog", jan, posts), Right("synagogue"))
    assertEquals(Forum.choose("Synagouge", jan, posts), Right("synagogue"))
    assertEquals(Forum.choose("signs of spring", jan, posts), Right("sign"))

  test("a tie, no head word or nothing to match is nobody's"):
    assert(Forum.choose("flag", jan, posts).isLeft)
    assert(Forum.choose("a nice ride", jan, posts).isLeft)
    assert(Forum.choose("(the)", jan, posts).isLeft)
    // Only a head word counts: `bike` is the shop's head and merely the sign post's qualifier.
    assertEquals(Forum.choose("bike", jan, posts), Right("bikeshop"))

  private val ny                       = ZoneId.of("America/New_York")
  private def at(iso: String): Instant = Instant.parse(iso)

  test("a scheduled post's title starts with its kickoff, in the competition's zone"):
    def kickoff(title: String) = Forum.kickoff(title, 2027, ny)
    assertEquals(
      kickoff("Jan 3 2pm - PWHL: Frost (A) vs Sea Lions (B)"),
      Some(at("2027-01-03T19:00:00Z")),
    )
    assertEquals(
      kickoff("January 3rd 2:30 PM – Frost vs Sea Lions"),
      Some(at("2027-01-03T19:30:00Z")),
    )
    assertEquals(kickoff("Jan 1, 5pm: Rose Bowl"), Some(at("2027-01-01T22:00:00Z")))
    assertEquals(kickoff("Feb 7 at 6:30pm - Super Bowl"), Some(at("2027-02-07T23:30:00Z")))
    assertEquals(kickoff("Mar 14 14:00 - Curling"), Some(at("2027-03-14T18:00:00Z")))
    assertEquals(kickoff("Jan 9 12am - Midnight"), Some(at("2027-01-09T05:00:00Z")))
    assertEquals(kickoff("Jan 9 12pm - Noon"), Some(at("2027-01-09T17:00:00Z")))
    // Summer time, which the season reaches in March.
    assertEquals(kickoff("Mar 15 2pm - Curling"), Some(at("2027-03-15T18:00:00Z")))
    assertEquals(kickoff("Rules and schedule"), None)
    assertEquals(kickoff("Jan 3 - no time"), None)
    assertEquals(kickoff("Feb 30 2pm - no such day"), None)

  private val events = List(
    "rose"  -> "Jan 1 5pm - Rose Bowl",
    "frost" -> "Jan 3 2pm - PWHL: Frost (A) vs Sea Lions (B)",
    "rules" -> "How to play",
    "curl"  -> "Jan 9 1pm - Curling",
    "curl2" -> "Jan 9 1pm - Curling again",
  )

  test("a ride's pick is for the next event to kick off after it began"):
    assertEquals(Forum.next(at("2027-01-01T13:00:00Z"), ny, events), Right("rose"))
    // After the Rose Bowl kicks off, picks are for the next game.
    assertEquals(Forum.next(at("2027-01-01T22:00:00Z"), ny, events), Right("frost"))
    assertEquals(Forum.next(at("2027-01-03T18:59:00Z"), ny, events), Right("frost"))
    // Two events at once, or none to come, is nobody's.
    assert(Forum.next(at("2027-01-05T12:00:00Z"), ny, events).isLeft)
    assert(Forum.next(at("2027-01-10T12:00:00Z"), ny, events).isLeft)
end ForumTest
