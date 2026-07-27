import notify2

notify2.init("My Python Service")

n = notify2.Notification(
    "Service Alert",
    "Something happened in my Python service",
    "dialog-warning"   # icon name
)

n.set_urgency(notify2.URGENCY_NORMAL)
n.set_timeout(5000)  # milliseconds
n.show()