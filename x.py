
import curses.ascii

# print(dir(curses.ascii))
# print("-----------------")
for k in dir(curses.ascii):
    print(f"{k}: {getattr(curses.ascii, k)}")

for k in dir(curses):
    print(f"{k}: {getattr(curses, k)}")
