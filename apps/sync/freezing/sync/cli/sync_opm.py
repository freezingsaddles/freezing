from freezing.sync.data.opm import OpmSync

from . import BaseCommand


class SyncOpmScript(BaseCommand):
    """Fetch the days OPM closed federal offices this season."""

    name = "sync-opm"

    description = "Sync OPM office closures."

    def execute(self, args):
        OpmSync(logger=self.logger).sync_closures()


def main():
    SyncOpmScript().run()


if __name__ == "__main__":
    main()
