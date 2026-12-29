import sys

if sys.argv[1:] == ["guard"]:
    from .guard import run
    run()
elif sys.argv[1:]:
    sys.exit("Usage: razpal          open the window\n       razpal guard    run the background service")
else:
    from .ui import main
    sys.exit(main())
