package freezing

import scala.util.Random

/** Simulated annealing over exchanges of players between teams. Points are a constraint, not the goal: within
  * `tolerance` of the target team points every assignment is as good as any other, so the search spends that freedom
  * keeping players within `radius` of their captains and parting last season's teammates. Antagonists never share a
  * team, couples never split, and no-pointers stay spread evenly across the teams.
  */
object Optimiser:

  /** Miles a team's points cost for every percent they stray past the tolerance, squared. */
  private final val PointsPenalty = 1e7

  /** Miles that a team holding antagonists costs, which no saving in distance outweighs. */
  private final val AntagonismPenalty = 1e6

  /** Zip codes further than this from the captain are taken to be bogus. */
  private final val MaxMiles = 50.0

  /** Pairs of athletes who were teammates last season. */
  def reunions(athletes: Seq[Athlete]): Int =
    athletes.flatMap(_.priorTeam).groupBy(identity).values.map(team => team.size * (team.size - 1) / 2).sum

  def optimise(
    assignment: Assignment
  )(using args: Args, polarities: Polarities, zipCodes: ZipCodes): Assignment =
    val teams   = assignment.teams.toVector
    val players = teams.flatMap(_.players)
    val index   = players.map(_.id).zipWithIndex.toMap
    val target  = assignment.points
    val random  = new Random(args.seed)

    // Couples move as one; a couple with a captain in it stays on the captain's team.
    val units =
      val captainIds = teams.map(_.captain).toSet
      val teamOf     = teams.zipWithIndex.flatMap((team, t) => team.players.map(_.id -> t)).toMap
      players.indices
        .groupBy: i =>
          val id = players(i).id
          (polarities.couples.find(_(id)).getOrElse(Set(id)), teamOf(id))
        .collect { case ((couple, _), unit) if (couple & captainIds).isEmpty => unit.toVector }
        .toVector

    val unitOf = Array.fill(players.size)(-1)
    for (unit, u) <- units.zipWithIndex; i <- unit do unitOf(i) = u

    val distance: Array[Array[Double]] = players.toArray.map: player =>
      teams.toArray.map: team =>
        val miles = for
          home    <- zipCodes.get(player.zipCode)
          captain <- team.athletes.find(_.id == team.captain).flatMap(c => zipCodes.get(c.zipCode))
        yield ((home - captain).min(MaxMiles) - args.radius).max(0)
        miles.getOrElse(0.0)

    val captains     = teams.map(team => team.athletes.find(_.id == team.captain).get)
    val zeroes       = teams.map(_.zeroes).sum
    val (minZ, maxZ) = (zeroes.floorDiv(teams.size), zeroes.ceilDiv(teams.size))

    def cost(t: Int, members: Vector[Int]): Double =
      val points   = captains(t).points + members.map(players(_).points).sum
      val excess   = (Math.abs(points - target) / target - args.tolerance).max(0) * 100
      val ids      = members.map(players(_).id).toSet + captains(t).id
      val conflict = polarities.antagonists.count(a => (ids & a).size > 1)
      members.map(distance(_)(t)).sum + PointsPenalty * excess * excess + AntagonismPenalty * conflict +
        args.reunion * reunions(captains(t) +: members.map(players))

    def zeroesOk(t: Int, members: Vector[Int]): Boolean =
      val z = members.count(players(_).zero) + (if captains(t).zero then 1 else 0)
      z >= minZ && z <= maxZ

    val members = teams.map(_.players.map(p => index(p.id)).toVector).toArray
    val costs   = members.indices.map(t => cost(t, members(t))).toArray
    var current = costs.sum
    var best    = (current, members.toVector)

    // The units in team b whose sizes add up to that of the unit leaving team a, if any do.
    def counterpart(b: Int, size: Int): Option[Vector[Int]] =
      val candidates = random.shuffle(members(b).map(unitOf).filter(_ >= 0).distinct)
      val chosen     = candidates.foldLeft(Vector.empty[Int]): (chosen, u) =>
        val taken = chosen.map(units(_).size).sum
        if taken + units(u).size <= size then chosen :+ u else chosen
      Option.when(chosen.map(units(_).size).sum == size)(chosen.flatMap(units))

    if units.nonEmpty && teams.size > 1 then
      for step <- 0 until args.iterations do
        val temperature = args.temperature * (1.0 - step.toDouble / args.iterations)
        val leaving     = units(random.nextInt(units.size))
        val a           = members.indexWhere(_.contains(leaving.head))
        val b           = (a + 1 + random.nextInt(teams.size - 1)) % teams.size
        for arriving <- counterpart(b, leaving.size) do
          val newA = members(a).filterNot(leaving.contains) ++ arriving
          val newB = members(b).filterNot(arriving.contains) ++ leaving
          if zeroesOk(a, newA) && zeroesOk(b, newB) then
            val (costA, costB) = (cost(a, newA), cost(b, newB))
            val delta          = costA + costB - costs(a) - costs(b)
            if delta <= 0 || random.nextDouble() < Math.exp(-delta / temperature) then
              members(a) = newA
              members(b) = newB
              costs(a) = costA
              costs(b) = costB
              current += delta
              if current < best._1 then best = (current, members.toVector)
          end if
        end for
    end if

    val optimised = teams
      .zip(best._2)
      .map: (team, members) =>
        Team(team.captain, captains(teams.indexOf(team)) :: members.map(players).toList)
    assignment.copy(teams = optimised.toList)
  end optimise
end Optimiser
