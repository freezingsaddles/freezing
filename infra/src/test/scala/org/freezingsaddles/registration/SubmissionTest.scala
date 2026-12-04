package org.freezingsaddles.registration

class SubmissionTest extends munit.FunSuite:
  test("a Strava id is the digits of what they typed"):
    assertEquals(Submission.stravaId("12345678"), Some(12345678L))
    assertEquals(Submission.stravaId("strava.com/athletes/99"), Some(99L))
    assertEquals(Submission.stravaId("my name"), None)
    assertEquals(Submission.stravaId("0"), None)

  test("yes, in either spelling, is playing; anything else, even blank, is a friend"):
    assertEquals(Submission.playing("Yes."), true)
    assertEquals(
      Submission.playing(
        "if-i-sign-up-i-will-play-not-even-snowmageddon-could-keep-me-from-playing"
      ),
      true,
    )
    assertEquals(Submission.playing("Just watching"), false)
    assertEquals(Submission.playing("  "), false)
end SubmissionTest
