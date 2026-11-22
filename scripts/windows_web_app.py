"""Start the browser edition with Windows system credentials."""

from coach import desktop_services

if desktop_services.current() is None:
    desktop_services.activate()

from app import main

main()
