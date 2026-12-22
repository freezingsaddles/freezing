package freezing

/** Model of athlete with points per day, this season's and over the prior seasons they rode, and the team they rode for
  * last season.
  */
case class Athlete(
  id: Long,
  name: String,
  email: String,
  discord: String,
  zipCode: String,
  willingCaptain: Boolean,
  dailyPoints: Double,
  priorDailyPoints: Option[Double],
  priorTeam: Option[Long] = None,
)(using args: Args):
  /** Effective daily points factoring in prior data if available */
  val points: Double = priorDailyPoints match
    case Some(prior) => dailyPoints * (1.0 - args.priorWeight) + prior * args.priorWeight
    case None        => dailyPoints

  def possibleCaptain: Boolean = willingCaptain && nonZero

  def nonCaptain: Boolean = !possibleCaptain

  /** Is a zero pointer. */
  def zero: Boolean = dailyPoints == 0

  /** Is not a zero pointer. */
  def nonZero: Boolean = !zero
end Athlete
