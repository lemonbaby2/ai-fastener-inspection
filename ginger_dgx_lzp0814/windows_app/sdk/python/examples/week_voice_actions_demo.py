from ginger_dgx_client import GingerDGX


ginger = GingerDGX("http://192.168.1.217:8877")

print("Health:", ginger.health())

# These calls enter the DGX command model and safety layer.
# The robot will move only when DGX runtime and safety checks allow it.
print("Nod:", ginger.nod())
print("Wave:", ginger.wave())
print("Stop:", ginger.stop())
