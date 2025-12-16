import pygame
import random
import json
import os
from collections import deque
from typing import Tuple, List

# ---------- CONFIG ----------
CELL_SIZE = 28
MAZE_COLS = 19   # odd numbers preferable
MAZE_ROWS = 21
SCREEN_MARGIN = 40
FPS = 60
SAVE_FILE = "pacman_scores.json"

PLAYER_COLOR = (255, 210, 0)
GHOST_COLORS = [(200,0,0),(0,200,255),(255,105,180),(255,165,0)]
PELLET_COLOR = (230,230,230)
POWER_PELLET_COLOR = (255,255,255)
BG_COLOR = (10,10,40)
WALL_COLOR = (0,0,120)
# Ghost states durations (sec)
FRIGHTENED_TIME = 7
SCATTER_TIME = 5
CHASE_TIME = 20
# ----------------------------

# ---------- Maze representation ----------
class Cell:
    def __init__(self, x:int, y:int):
        self.x = x; self.y = y
        # walls: N,E,S,W
        self.walls = {"N":True,"E":True,"S":True,"W":True}
        self.pellet = False
        self.power = False

    def has_wall(self, direction):
        return self.walls.get(direction, True)

class Maze:
    def __init__(self, cols:int, rows:int):
        self.cols = cols; self.rows = rows
        self.grid = [Cell(x,y) for y in range(rows) for x in range(cols)]
        self.generate_default_layout()
        self.populate_pellets()

    def index(self,x,y):
        if x <0 or y<0 or x>=self.cols or y>=self.rows:
            return None
        return y*self.cols + x

    def cell(self,x,y):
        idx = self.index(x,y)
        return None if idx is None else self.grid[idx]

    def generate_default_layout(self):
        # For simplicity: create a perimeter walls and some internal walls to form a maze-like area.
        for c in self.grid:
            c.walls = {"N":False,"E":False,"S":False,"W":False}
            # set perimeter walls
            if c.y == 0: c.walls["N"] = True
            if c.y == self.rows-1: c.walls["S"] = True
            if c.x == 0: c.walls["W"] = True
            if c.x == self.cols-1: c.walls["E"] = True

        # create a simple static pattern of walls to look like a Pac-Man maze (not perfect)
        for y in range(2, self.rows-2, 2):
            for x in range(2, self.cols-2, 3):
                c = self.cell(x,y)
                if c:
                    c.walls["N"] = True
                    above = self.cell(x,y-1)
                    if above: above.walls["S"] = True
        # Add some vertical bars
        for x in range(2, self.cols-2, 4):
            for y in range(2, self.rows-2):
                c = self.cell(x,y)
                if c:
                    c.walls["W"] = True
                    left = self.cell(x-1,y)
                    if left: left.walls["E"] = True

        # adjust to ensure connectivity: open some connections randomly
        for _ in range(60):
            cx = random.randint(1,self.cols-2)
            cy = random.randint(1,self.rows-2)
            c = self.cell(cx,cy)
            if c:
                # randomly remove one wall
                d = random.choice(["N","E","S","W"])
                c.walls[d] = False
                opp = {"N":"S","S":"N","E":"W","W":"E"}[d]
                nb = self.cell(cx + (1 if d=="E" else -1 if d=="W" else 0),
                               cy + (1 if d=="S" else -1 if d=="N" else 0))
                if nb: nb.walls[opp] = False

    def populate_pellets(self):
        # place pellets in non-wall cells
        for c in self.grid:
            # consider cell center as traversable if not completely walled
            if not (c.walls["N"] and c.walls["E"] and c.walls["S"] and c.walls["W"]):
                c.pellet = True
                c.power = False
        # randomly place a few power pellets
        candidates = [c for c in self.grid if c.pellet]
        chosen = random.sample(candidates, k=min(6, len(candidates)))
        for c in chosen:
            c.power = True
            c.pellet = True

    def pellets_remaining(self):
        return sum(1 for c in self.grid if c.pellet)

    def neighbors_with_no_wall(self, x,y):
        cell = self.cell(x,y)
        if not cell: return []
        dirs = [("N",(0,-1)),("E",(1,0)),("S",(0,1)),("W",(-1,0))]
        results=[]
        for d,(dx,dy) in dirs:
            if not cell.walls[d]:
                nx,ny = x+dx, y+dy
                if self.cell(nx,ny):
                    results.append((nx,ny))
        return results

# ---------- Entities ----------
class Entity:
    def __init__(self, x:int, y:int, color=(255,0,0)):
        self._x = x
        self._y = y
        self._fx = float(x)
        self._fy = float(y)
        self._color = color

    def get_position(self) -> Tuple[int,int]:
        return (self._x, self._y)

    def set_position(self, x:int, y:int):
        self._x = x; self._y = y
        self._fx = float(x); self._fy = float(y)

    def update(self, game, dt):
        pass

    def draw(self, surface, ox, oy):
        px = ox + self._x*CELL_SIZE + CELL_SIZE//2
        py = oy + self._y*CELL_SIZE + CELL_SIZE//2
        pygame.draw.circle(surface, self._color, (px,py), CELL_SIZE//2 - 3)

class Player(Entity):
    def __init__(self, x:int, y:int):
        super().__init__(x,y,PLAYER_COLOR)
        # movement: maintain float position for smooth motion
        self._fx = float(x); self._fy = float(y)
        self._speed = 6.0  # cells per second
        self._dir = (0,0)  # desired dir as grid delta
        self._next_dir = (0,0)
        self.lives = 3
        self.score = 0

    def handle_input(self, keys):
        if keys[pygame.K_UP] or keys[pygame.K_w]:
            self._next_dir = (0,-1)
        elif keys[pygame.K_DOWN] or keys[pygame.K_s]:
            self._next_dir = (0,1)
        elif keys[pygame.K_LEFT] or keys[pygame.K_a]:
            self._next_dir = (-1,0)
        elif keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            self._next_dir = (1,0)

    def update(self, game, dt):
        maze = game.maze
        # attempt to turn if possible when at center of cell
        # current integer cell
        cx,cy = int(round(self._fx)), int(round(self._fy))
        # if request turn and the path is open, set dir
        if self._next_dir != (0,0):
            nx,ny = cx + self._next_dir[0], cy + self._next_dir[1]
            if (nx,ny) in maze.neighbors_with_no_wall(cx,cy):
                self._dir = self._next_dir
        # if current dir blocked, stop at center
        if self._dir != (0,0):
            nx,ny = cx + self._dir[0], cy + self._dir[1]
            if (nx,ny) not in maze.neighbors_with_no_wall(cx,cy):
                # blocked; stop
                self._dir = (0,0)
        # move smoothly
        self._fx += self._dir[0] * self._speed * dt
        self._fy += self._dir[1] * self._speed * dt
        # clamp to bounds and snap to cell center if overshoot
        # keep within 0..cols-1, 0..rows-1
        self._fx = max(0, min(self._fx, maze.cols-1))
        self._fy = max(0, min(self._fy, maze.rows-1))
        # update integer position
        self._x = int(round(self._fx))
        self._y = int(round(self._fy))

        # collect pellet if present in current cell center (snap)
        c = maze.cell(self._x, self._y)
        if c and c.pellet:
            # collect
            c.pellet = False
            if c.power:
                game.on_power_pellet()
                self.score += 50
            else:
                self.score += 10

class Ghost(Entity):
    def __init__(self, x:int, y:int, color=(200,0,0), name="Blinky"):
        super().__init__(x,y,color)
        self._start_pos = (x,y)
        self._state = "scatter"   # scatter, chase, frightened
        self._state_timer = 0.0
        self._speed = 6.0  # cells per second (same as player)
        self._path = []
        self._fright_timer = 0.0
        self._target = None
        self.name = name

    def reset(self):
        self.set_position(*self._start_pos)
        self._state = "scatter"
        self._path = []
        self._fright_timer = 0.0
        self._target = None

    def set_frightened(self, duration):
        self._state = "frightened"
        self._fright_timer = duration
        self._path = []
        self._target = None

    def update(self, game, dt):
        # manage state timers
        if self._state == "frightened":
            self._fright_timer -= dt
            if self._fright_timer <= 0:
                self._state = "chase"
        else:
            self._state_timer -= dt
            if self._state_timer <= 0:
                # toggle between chase and scatter
                if self._state == "scatter":
                    self._state = "chase"
                    self._state_timer = CHASE_TIME
                else:
                    self._state = "scatter"
                    self._state_timer = SCATTER_TIME

        # Decide target
        if self._state == "frightened":
            # random move
            targets = game.maze.neighbors_with_no_wall(self._x,self._y)
            if targets:
                self._target = random.choice(targets)
            else:
                self._target = (self._x, self._y)

        # chase: pathfind to player (BFS)
        if self._state in ("chase","scatter"):
            # target at player for chase, corner for scatter
            if self._state == "chase":
                target = game.player.get_position()
            else:
                # scatter target: choose a corner per ghost index/color maybe
                # but we pick top-left or other based on name
                if self.name == "Blinky":
                    target = (game.maze.cols-1, 0)
                elif self.name == "Pinky":
                    target = (0,0)
                elif self.name == "Inky":
                    target = (game.maze.cols-1, game.maze.rows-1)
                else:
                    target = (0, game.maze.rows-1)

            # compute path only if none or randomly occasionally to diversify
            if not self._path or random.random() < 0.02:
                self._path = self.find_path(game.maze, (self._x,self._y), target)

            if self._path:
                self._target = self._path.pop(0)
            else:
                # fallback random
                nb = game.maze.neighbors_with_no_wall(self._x,self._y)
                if nb:
                    self._target = random.choice(nb)
                else:
                    self._target = (self._x, self._y)

        # Move towards target
        if self._target:
            tx, ty = self._target
            dx = tx - self._fx
            dy = ty - self._fy
            dist = (dx**2 + dy**2)**0.5
            if dist > 0:
                move_dist = self._speed * dt
                if move_dist >= dist:
                    self._fx = tx
                    self._fy = ty
                    self._x = int(round(tx))
                    self._y = int(round(ty))
                    self._target = None
                else:
                    self._fx += (dx / dist) * move_dist
                    self._fy += (dy / dist) * move_dist
                    self._x = int(round(self._fx))
                    self._y = int(round(self._fy))

    def find_path(self, maze:Maze, start:Tuple[int,int], target:Tuple[int,int]) -> List[Tuple[int,int]]:
        # BFS on cell graph; returns list of steps excluding start, including target
        sx,sy = start
        tx,ty = target
        if (sx,sy) == (tx,ty):
            return []
        q = deque()
        q.append((sx,sy))
        visited = { (sx,sy): None }
        while q:
            cx,cy = q.popleft()
            if (cx,cy) == (tx,ty):
                # reconstruct
                path = []
                cur = (cx,cy)
                while cur != (sx,sy):
                    path.append(cur)
                    cur = visited[cur]
                path.reverse()
                return path
            for nx,ny in maze.neighbors_with_no_wall(cx,cy):
                if (nx,ny) not in visited:
                    visited[(nx,ny)] = (cx,cy)
                    q.append((nx,ny))
        return []

# ---------- Utils ----------
def save_score(name:str, score:int):
    data=[]
    if os.path.exists(SAVE_FILE):
        try:
            with open(SAVE_FILE,"r") as f:
                data = json.load(f)
        except:
            data = []
    data.append({"name":name,"score":score})
    with open(SAVE_FILE,"w") as f:
        json.dump(data,f,indent=2)

# ---------- Renderer ----------
class Renderer:
    def __init__(self, screen, maze:Maze):
        self.screen = screen
        self.maze = maze
        self.ox = SCREEN_MARGIN
        self.oy = SCREEN_MARGIN
        self.font = pygame.font.SysFont(None, 24)

    def draw(self, game):
        self.screen.fill(BG_COLOR)
        # draw cells: background, pellets, walls
        for y in range(self.maze.rows):
            for x in range(self.maze.cols):
                c = self.maze.cell(x,y)
                px = self.ox + x*CELL_SIZE
                py = self.oy + y*CELL_SIZE
                # cell bg
                pygame.draw.rect(self.screen, (20,20,60), (px,py,CELL_SIZE,CELL_SIZE))
                # walls (draw thick lines)
                if c.walls["N"]:
                    pygame.draw.line(self.screen, WALL_COLOR, (px,py),(px+CELL_SIZE,py),3)
                if c.walls["E"]:
                    pygame.draw.line(self.screen, WALL_COLOR, (px+CELL_SIZE,py),(px+CELL_SIZE,py+CELL_SIZE),3)
                if c.walls["S"]:
                    pygame.draw.line(self.screen, WALL_COLOR, (px,py+CELL_SIZE),(px+CELL_SIZE,py+CELL_SIZE),3)
                if c.walls["W"]:
                    pygame.draw.line(self.screen, WALL_COLOR, (px,py),(px,py+CELL_SIZE),3)
                # pellets
                if c.pellet:
                    cx = px + CELL_SIZE//2
                    cy = py + CELL_SIZE//2
                    if c.power:
                        pygame.draw.circle(self.screen, POWER_PELLET_COLOR, (cx,cy), 6)
                    else:
                        pygame.draw.circle(self.screen, PELLET_COLOR, (cx,cy), 3)
        # draw entities
        for e in game.ghosts:
            # ghost color changes when frightened
            col = (100,100,255) if e._state == "frightened" else e._color
            px = self.ox + e._fx*CELL_SIZE + CELL_SIZE//2
            py = self.oy + e._fy*CELL_SIZE + CELL_SIZE//2
            pygame.draw.circle(self.screen, col, (px,py), CELL_SIZE//2 - 3)
        # draw player (Pac-Man) with mouth direction (simple)
        p = game.player
        px = self.ox + p._fx*CELL_SIZE + CELL_SIZE//2
        py = self.oy + p._fy*CELL_SIZE + CELL_SIZE//2
        pygame.draw.circle(self.screen, PLAYER_COLOR, (int(px),int(py)), CELL_SIZE//2 - 3)
        # HUD
        hud = f"Score: {game.player.score}   Lives: {game.player.lives}   Pellets: {self.maze.pellets_remaining()}"
        surf = self.font.render(hud, True, (220,220,220))
        self.screen.blit(surf, (10,10))

# ---------- Game ----------
class Game:
    def __init__(self):
        pygame.init()
        self.maze = Maze(MAZE_COLS, MAZE_ROWS)
        self.width = self.maze.cols*CELL_SIZE + SCREEN_MARGIN*2
        self.height = self.maze.rows*CELL_SIZE + SCREEN_MARGIN*2
        self.screen = pygame.display.set_mode((self.width, self.height))
        pygame.display.set_caption("SimplePacman - UAS PBO")
        self.clock = pygame.time.Clock()
        self.renderer = Renderer(self.screen, self.maze)

        # initialize player near top-left open spot
        self.player = Player(1,1)
        self.player._fx = 1.0; self.player._fy = 1.0

        # ghosts around center
        midx = self.maze.cols//2
        midy = self.maze.rows//2
        self.ghosts = [
            Ghost(midx, midy, GHOST_COLORS[0], name="Blinky"),
            Ghost(midx-1, midy, GHOST_COLORS[1], name="Pinky"),
            Ghost(midx+1, midy, GHOST_COLORS[2], name="Inky"),
            Ghost(midx, midy+1, GHOST_COLORS[3], name="Clyde"),
        ]
        # set initial state timers
        for g in self.ghosts:
            g._state = "scatter"
            g._state_timer = SCATTER_TIME

        self.running = True
        self.level = 1
        self.game_over = False
        self.frightened_timer = 0.0

    def on_power_pellet(self):
        # set all ghosts to frightened state
        for g in self.ghosts:
            g.set_frightened(FRIGHTENED_TIME)

    def respawn_positions(self):
        # place player and ghosts back to start positions
        self.player.set_position(1,1); self.player._fx = 1.0; self.player._fy = 1.0
        midx = self.maze.cols//2; midy = self.maze.rows//2
        for i,g in enumerate(self.ghosts):
            g.set_position(midx + (i%2), midy + (i//2))
            g._path = []
            g._state = "scatter"
            g._state_timer = SCATTER_TIME
            g._target = None

    def update(self, dt):
        if self.game_over:
            return
        # handle input
        keys = pygame.key.get_pressed()
        if keys[pygame.K_ESCAPE]:
            self.running = False
        self.player.handle_input(keys)

        # update player
        self.player.update(self, dt)

        # check pellet count
        if self.maze.pellets_remaining() == 0:
            # level complete: increase difficulty (repopulate maze slightly different)
            self.level += 1
            self.maze = Maze(self.maze.cols, self.maze.rows)
            self.renderer.maze = self.maze
            self.respawn_positions()

        # update ghosts
        for g in self.ghosts:
            g.update(self, dt)

        # check collisions (player vs ghosts)
        for g in self.ghosts:
            if (g._x, g._y) == (self.player._x, self.player._y):
                if g._state == "frightened":
                    # eat ghost
                    self.player.score += 200
                    g.reset()  # send back to start
                else:
                    # player dies
                    self.player.lives -= 1
                    if self.player.lives <= 0:
                        self.game_over = True
                    else:
                        # teleport back
                        self.respawn_positions()

    def run(self):
        while self.running:
            dt = self.clock.tick(FPS) / 1000.0
              # seconds
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False

            self.update(dt)
            self.renderer.draw(self)
            pygame.display.flip()

            if self.game_over:
                print("Game Over! Final Score:", self.player.score)
                save_score("Player", self.player.score)
                # show Game Over screen for a bit
                self.show_game_over()

        pygame.quit()

    def show_game_over(self):
        font = pygame.font.SysFont(None, 48)
        small = pygame.font.SysFont(None, 28)
        done = False
        timer = 0.0
        while not done and timer < 5.0:
            dt = self.clock.tick(FPS)/1000.0
            timer += dt
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    done = True
                if ev.type == pygame.KEYDOWN:
                    done = True
            self.screen.fill((0,0,0))
            txt = font.render("GAME OVER", True, (255,50,50))
            sub = small.render(f"Score: {self.player.score}   Press any key to exit", True, (255,255,255))
            self.screen.blit(txt, (self.width//2 - txt.get_width()//2, self.height//2 - 40))
            self.screen.blit(sub, (self.width//2 - sub.get_width()//2, self.height//2 + 10))
            pygame.display.flip()
        self.running = False

if __name__ == "__main__":
    game = Game()
    game.run()
