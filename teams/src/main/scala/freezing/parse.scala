package freezing

import scaloi.Zero
import scaloi.syntax.collection.*

extension (self: CsvRows)
  def toZipCodes: ZipCodes =
    self
      .map: row =>
        ZipCode(row("Zip Code"), row.double("Latitude"), row.double("Longitude"))
      .groupUniqBy(_.zipCode)

  def toListSetLong: List[Set[Long]] =
    self.map: row =>
      row.values.map(_.toLong).toSet

  def toAthletes(using args: Args): List[Athlete] =
    self.map: row =>
      Athlete(
        row.long("athlete_id"),
        row("first_name").trim + " " + row("last_name").trim,
        row("email"),
        row("discord"),
        row("zip_code"),
        row("captain") == "yes",
        row.double("daily_points"),
        Option(row("prior_daily_points")).filter(_.nonEmpty).map(_.toDouble),
        row.get("prior_team").filter(_.nonEmpty).map(_.toLong),
      )

end extension

extension (self: Map[String, String])
  def long(key: String): Long     = self(key).toLong
  def double(key: String): Double = self(key).toDouble
