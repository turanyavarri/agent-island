from game import run_game, load_services
from adapters import island_hooks

run_game(
    services=load_services(hooks=island_hooks()),
    island_mode="quick",
    private_visibility="participants",
    quota_policy="starter",
    pick_name=True,
)