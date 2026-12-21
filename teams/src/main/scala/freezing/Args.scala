package freezing

import scalaz.syntax.std.boolean.*
import scopt.OParser

import java.io.File

/** Team allocation arguments. */
case class Args(
  registrationsCsv: File = new File("."),
  outputCsv: File = new File("."),
  outputMap: Option[File] = None,
  zipCodesCsv: Option[File] = None,
  antagonistsCsv: Option[File] = None,
  couplesCsv: Option[File] = None,
  priorWeight: Double = 0.25,
  tolerance: Double = 0.02,
  iterations: Int = 1_000_000,
  temperature: Double = 10.0,
  seed: Long = 0,
  minTeamSize: Int = 10,
)

/** Argument parsing. */
object Args:

  /** Parse arguments. */
  def apply(args: Seq[String]): Option[Args] = OParser.parse(parser, args, defaults)

  private val defaults = Args()

  private val builder = OParser.builder[Args]

  private val parser =
    import builder.*
    OParser.sequence(
      programName("FreezingTeams"),
      head("Freezing teams", "0.3"),
      opt[File]("registrations")
        .action((x, c) => c.copy(registrationsCsv = x))
        .text("registrations CSV file, from registrations.sql")
        .validate(fileExists)
        .required(),
      opt[File]("out")
        .action((x, c) => c.copy(outputCsv = x))
        .text("output CSV file")
        .required(),
      opt[File]("map")
        .action((x, c) => c.copy(outputMap = Some(x)))
        .text("output map file"),
      opt[File]("antagonists")
        .action((x, c) => c.copy(antagonistsCsv = Some(x)))
        .text("antagonists CSV file")
        .validate(fileExists),
      opt[File]("couples")
        .action((x, c) => c.copy(couplesCsv = Some(x)))
        .text("couples CSV file")
        .validate(fileExists),
      opt[File]("zipCodes")
        .action((x, c) => c.copy(zipCodesCsv = Some(x)))
        .text("zip code lat/long CSV file")
        .validate(fileExists),
      opt[Double]("priorWeight")
        .action((x, c) => c.copy(priorWeight = x))
        .text(s"prior seasons' weighting [0.0, 1.0] (default ${defaults.priorWeight})")
        .validate(x => ((x >= 0.0) && (x <= 1.0) either (()) or "Must be between 0.0 and 1.0").toEither)
        .optional(),
      opt[Double]("tolerance")
        .action((x, c) => c.copy(tolerance = x))
        .text(s"how far a team's points may stray from the target, as a fraction (default ${defaults.tolerance})")
        .validate(x => ((x >= 0.0) either (()) or "Must be non-negative").toEither)
        .optional(),
      opt[Int]("iterations")
        .action((x, c) => c.copy(iterations = x))
        .text(s"exchanges to try (default ${defaults.iterations})")
        .optional(),
      opt[Long]("seed")
        .action((x, c) => c.copy(seed = x))
        .text(s"random seed; another gives another assignment as good (default ${defaults.seed})")
        .optional()
    )
  end parser

  /** Validate that an input file exists. */
  def fileExists(file: File): Either[String, Unit] =
    (file.exists either (()) or s"Not found: $file").toEither
end Args
