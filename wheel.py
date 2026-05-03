import pandas as pd
import random
import math
import pygame
import sys
from pathlib import Path


pygame.mixer.init()
pygame.mixer.set_num_channels(32)

_sound_cache = {}

def play_sound(path):
    if path not in _sound_cache:
        _sound_cache[path] = pygame.mixer.Sound(path)
    _sound_cache[path].play()

sheet_id = "1J2LBKQIkF6-p3dabYdfUjl82jL_R9Ue07G0PHwD--4w"
url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv"
movies = pd.read_csv(url)
movies = movies.dropna(subset = ['Movie Title'])


options = movies['Movie Title'].tolist()
weights = movies['Randomness Percentage Allocated'].tolist()

"""
Movie Night Weighted Plinko Picker

Install once:
    pip install pygame

Run:
    python movie_plinko_picker.py

How it works:
- Edit MOVIES below.
- Weight controls the width of each movie's bottom bucket.
- Bigger bucket = higher chance.
- Press SPACE to drop the ball.
- Press R to reset after a winner.

This uses simple Plinko-style physics: gravity, bouncy pegs, walls, and weighted bucket sizes.
"""

# This notebook/script expects these two variables to already exist:
# options = ["Movie 1", "Movie 2", ...]
# weights = [5, 2, ...]
#
# Do NOT redefine options/weights here if you already created them in a previous notebook cell.
if "options" not in globals() or "weights" not in globals():
    raise NameError("Define options and weights before running this cell.")

if len(options) != len(weights):
    raise ValueError("options and weights must be the same length.")

MOVIES = list(zip(options, weights))

# Optional custom background image.
# Put the image in the same folder as this script, then set the filename here.
# Example: BACKGROUND_IMAGE = "movie_night_background.jpg"
BACKGROUND_IMAGE = "images/cheese.jpeg"

WIDTH, HEIGHT = 2600, 1450
FPS = 60

BOARD_LEFT = 70
BOARD_RIGHT = WIDTH - 560   # leave room on the right for a readable movie list
BOARD_TOP = 90
BOARD_BOTTOM = HEIGHT - 115
BUCKET_TOP = HEIGHT - 250

# Smaller ball makes 34 physical slots possible without needing a ridiculous monitor.
BALL_RADIUS = 6
PEG_RADIUS = 7
MIN_BUCKET_WIDTH = 31   # any true bucket smaller than this gets rounded up so the ball can fit

GRAVITY = 0.21
BOUNCE = 0.93
WALL_BOUNCE = 0.86
FRICTION = 0.998
SETTLE_FRAMES_NEEDED = 24
BUCKET_COMMIT_DEPTH = 60   # once the ball is this far into the bucket zone, lock the winner

BG = (12, 18, 32)
BOARD = (22, 32, 52)
WHITE = (235, 241, 255)
MUTED = (145, 158, 180)
BLUE = (92, 165, 255)
YELLOW = (255, 210, 92)
GREEN = (94, 234, 164)
PEG = (190, 202, 220)
BUCKET_COLORS = [
    (56, 189, 248),
    (129, 140, 248),
    (244, 114, 182),
    (251, 191, 36),
    (52, 211, 153),
    (248, 113, 113),
    (168, 85, 247),
]

pygame.init()
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Movie Night Weighted Plinko")
clock = pygame.time.Clock()
font = pygame.font.SysFont("arial", 22)
big_font = pygame.font.SysFont("arial", 42, bold=True)
small_font = pygame.font.SysFont("arial", 16)
movie_list_font = pygame.font.SysFont("arial", 20)
bucket_font = pygame.font.SysFont("arial", 14, bold=True)
winner_font = pygame.font.SysFont("arial", 28, bold=True)
popup_title_font = pygame.font.SysFont("arial", 34, bold=True)
popup_movie_font = pygame.font.SysFont("arial", 42, bold=True)


def clean_movies(movies):
    cleaned = []
    for title, weight in movies:
        try:
            # Handle strings like "0.88%" or "1.45"
            if isinstance(weight, str):
                weight = weight.strip().replace("%", "")
            weight = float(weight)
        except ValueError:
            continue

        if title.strip() and weight > 0:
            cleaned.append((title.strip(), weight))

    return cleaned


MOVIES = clean_movies(MOVIES)
if len(MOVIES) < 2:
    raise ValueError("Add at least two movies with positive weights.")


def make_buckets(movies):
    # Randomize the physical bucket order each run.
    # Width controls the real Plinko chance.
    movies = movies[:]
    random.shuffle(movies)

    total_weight = sum(weight for _, weight in movies)
    usable_width = BOARD_RIGHT - BOARD_LEFT

    # First calculate each movie's true proportional width.
    raw_items = []
    for title, weight in movies:
        true_chance = weight / total_weight * 100
        true_width = usable_width * (weight / total_weight)
        raw_items.append(
            {
                "title": title,
                "weight": weight,
                "true_chance": true_chance,
                "true_width": true_width,
                "floored": true_width < MIN_BUCKET_WIDTH,
            }
        )

    # Only tiny buckets get rounded up to the physical minimum.
    floored_items = [item for item in raw_items if item["floored"]]
    normal_items = [item for item in raw_items if not item["floored"]]

    floored_width_total = MIN_BUCKET_WIDTH * len(floored_items)
    if floored_width_total >= usable_width:
        raise ValueError(
            "Too many tiny buckets for this board size. Increase WIDTH, shrink BALL_RADIUS, "
            "or reduce the number of movies."
        )

    remaining_width = usable_width - floored_width_total
    normal_weight_total = sum(item["weight"] for item in normal_items)

    # Assign final physical widths.
    # Small movies get exactly MIN_BUCKET_WIDTH.
    # Everything else shares the remaining board width proportionally.
    for item in raw_items:
        if item["floored"]:
            item["bucket_width"] = MIN_BUCKET_WIDTH
        else:
            item["bucket_width"] = remaining_width * (item["weight"] / normal_weight_total)

    buckets = []
    x = BOARD_LEFT
    for i, item in enumerate(raw_items):
        bucket_width = item["bucket_width"]
        buckets.append(
            {
                "title": item["title"],
                "weight": item["weight"],
                "left": x,
                "right": x + bucket_width,
                "color": BUCKET_COLORS[i % len(BUCKET_COLORS)],
                "chance": item["true_chance"],
                "visual_chance": bucket_width / usable_width * 100,
                "was_rounded_up": item["floored"],
            }
        )
        x += bucket_width

    buckets[-1]["right"] = BOARD_RIGHT
    return buckets


def make_pegs():
    pegs = []
    rows = 28
    row_gap = 45
    col_gap = 58

    # Add vertical spacing before buckets for suspense
    bottom_gap = 120  # free-fall space before buckets; increase for more dramatic drop

    random_sound_list = list(Path("./audio").iterdir())

    # Fill pins across the entire playable board, including near the side walls.
    # The alternating row offset keeps it Plinko-like instead of vertical columns.
    for row in range(rows):
        y = BOARD_TOP + 85 + row * row_gap

        # Stop placing pegs before reaching the bucket zone to create a gap
        if y > BUCKET_TOP - bottom_gap:
            break
        offset = 0 if row % 2 == 0 else col_gap / 2
        x = BOARD_LEFT + BALL_RADIUS + PEG_RADIUS + 8 + offset

        
        peg_sound = "audio/" + random_sound_list[random.randrange(0, len(random_sound_list))].name

        while x < BOARD_RIGHT - BALL_RADIUS - PEG_RADIUS - 8:
            pegs.append((x, y, peg_sound))
            x += col_gap

    return pegs


class Ball:
    def __init__(self):
        self.launcher_phase = random.uniform(0, math.tau)
        self.reset(waiting=True)

    def reset(self, waiting=False):
        self.launcher_phase = random.uniform(0, math.tau)
        self.x = (BOARD_LEFT + BOARD_RIGHT) / 2
        self.y = BOARD_TOP + 20
        self.vx = 0
        self.vy = 0
        self.active = not waiting
        self.waiting = waiting
        self.settled = False
        self.winner = None
        self.settle_frames = 0
        self.winner_announced = False

    def update_launcher(self):
        if not self.waiting:
            return

        center_x = (BOARD_LEFT + BOARD_RIGHT) / 2
        travel = (BOARD_RIGHT - BOARD_LEFT) * 0.46
        self.launcher_phase += 0.035
        self.x = center_x + math.sin(self.launcher_phase) * travel
        self.y = BOARD_TOP + 20

    def drop(self):
        self.waiting = False
        self.active = True
        self.vx = random.uniform(-2.2, 2.2)
        self.vy = 0

    def update(self, pegs, buckets):
        if self.waiting:
            self.update_launcher()
            return

        if not self.active:
            return

        self.vy += GRAVITY
        self.x += self.vx
        self.y += self.vy
        self.vx *= FRICTION

        # Wraparound side bounds.
        # If the ball exits one side of the board, it re-enters from the other side.
        if self.x + BALL_RADIUS < BOARD_LEFT:
            self.x = BOARD_RIGHT - BALL_RADIUS
        elif self.x - BALL_RADIUS > BOARD_RIGHT:
            self.x = BOARD_LEFT + BALL_RADIUS

        # Peg collisions
        for peg_x, peg_y, peg_sound in pegs:
            dx = self.x - peg_x
            dy = self.y - peg_y
            dist = math.hypot(dx, dy)
            min_dist = BALL_RADIUS + PEG_RADIUS

            if 0 < dist < min_dist:
                nx = dx / dist
                ny = dy / dist

                # Push ball outside peg
                overlap = min_dist - dist
                self.x += nx * overlap
                self.y += ny * overlap

                # Reflect velocity across collision normal
                dot = self.vx * nx + self.vy * ny
                self.vx -= 2 * dot * nx
                self.vy -= 2 * dot * ny

                self.vx *= BOUNCE
                self.vy *= BOUNCE

                # Add tiny randomness so repeated drops do not look identical
                self.vx += random.uniform(-1.05, 1.05)

                #Add sound fx
                play_sound(peg_sound)

        # Solid bucket divider collisions.
        # These are real physical walls: once the ball enters the bucket area,
        # it can only be in one slot.
        if self.y + BALL_RADIUS > BUCKET_TOP:
            for bucket in buckets[:-1]:
                wall_x = bucket["right"]
                if abs(self.x - wall_x) < BALL_RADIUS + 5 and self.y < BOARD_BOTTOM:
                    if self.x < wall_x:
                        self.x = wall_x - BALL_RADIUS - 5
                        self.vx = -abs(self.vx) * WALL_BOUNCE
                    else:
                        self.x = wall_x + BALL_RADIUS + 5
                        self.vx = abs(self.vx) * WALL_BOUNCE

        # Lock in a winner once the CENTER of the ball is clearly inside the bucket zone.
        # This avoids the old issue where it looked landed but never got slow enough.
        if self.y >= BUCKET_TOP + BUCKET_COMMIT_DEPTH and not self.winner:
            self.active = False
            self.settled = True
            self.winner = get_bucket_for_x(self.x, buckets)
            return

        # Bottom landing
        if self.y + BALL_RADIUS >= BOARD_BOTTOM:
            self.y = BOARD_BOTTOM - BALL_RADIUS
            self.vy = 0
            self.vx *= 0.9

            # More reliable settling: after it sits at the bottom for a short time,
            # declare the bucket instead of waiting for perfect stillness.
            self.settle_frames += 1
            if self.settle_frames >= SETTLE_FRAMES_NEEDED or abs(self.vx) < 0.25:
                self.active = False
                self.settled = True
                self.winner = get_bucket_for_x(self.x, buckets)
        else:
            self.settle_frames = 0


def get_bucket_for_x(x, buckets):
    # Official rule: the ball's CENTER decides the winner.
    # If the ball overlaps two boxes visually, ignore the edge overlap and use center-x.
    for bucket in buckets:
        if bucket["left"] <= x < bucket["right"]:
            return bucket
    return buckets[-1]


def draw_text(surface, text, pos, color=WHITE, font_obj=font, center=False):
    rendered = font_obj.render(str(text), True, color)
    rect = rendered.get_rect()
    if center:
        rect.center = pos
    else:
        rect.topleft = pos
    surface.blit(rendered, rect)


def draw_wrapped_center(surface, text, rect, color=WHITE, font_obj=small_font):
    words = text.split()
    lines = []
    line = ""

    for word in words:
        test = f"{line} {word}".strip()
        if font_obj.size(test)[0] <= rect.width - 10:
            line = test
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)

    total_h = len(lines) * font_obj.get_height()
    y = rect.centery - total_h / 2
    for line in lines[:3]:
        rendered = font_obj.render(line, True, color)
        line_rect = rendered.get_rect(center=(rect.centerx, y + font_obj.get_height() / 2))
        surface.blit(rendered, line_rect)
        y += font_obj.get_height()


def load_background():
    if not BACKGROUND_IMAGE:
        return None

    try:
        image = pygame.image.load(BACKGROUND_IMAGE).convert()
        return pygame.transform.smoothscale(image, (WIDTH, HEIGHT))
    except Exception as e:
        print(f"Could not load background image: {e}")
        return None


background = load_background()


def draw_winner_popup(ball):
    if not ball.winner:
        return

    shade = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 145))
    screen.blit(shade, (0, 0))

    popup = pygame.Rect(0, 0, 650, 260)
    popup.center = (WIDTH / 2, HEIGHT / 2)
    pygame.draw.rect(screen, (17, 24, 39), popup, border_radius=26)
    pygame.draw.rect(screen, GREEN, popup, width=4, border_radius=26)

    draw_text(screen, "Tonight's Movie", (popup.centerx, popup.top + 42), MUTED, popup_title_font, center=True)
    draw_wrapped_center(
        screen,
        ball.winner["title"],
        pygame.Rect(popup.left + 40, popup.top + 90, popup.width - 80, 90),
        GREEN,
        popup_movie_font,
    )
    draw_text(screen, "SPACE = drop again    R = reset", (popup.centerx, popup.bottom - 48), WHITE, font, center=True)


def draw_board(pegs, buckets, ball, history):
    if background:
        # draw outside board first
        screen.fill(BG)

        board_rect = pygame.Rect(
            BOARD_LEFT,
            BOARD_TOP,
            BOARD_RIGHT - BOARD_LEFT,
            BOARD_BOTTOM - BOARD_TOP
        )

        # scale background to board size
        board_bg = pygame.transform.smoothscale(
            background,
            (board_rect.width, board_rect.height)
        )

        # draw image ONLY inside board
        screen.blit(board_bg, board_rect.topleft)

        # optional dark overlay for readability
        overlay = pygame.Surface((board_rect.width, board_rect.height), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 110))
        screen.blit(overlay, board_rect.topleft)

    else:
        screen.fill(BG)

    draw_text(screen, "Movie Night Weighted Plinko", (70, 28), WHITE, big_font)
    draw_text(screen, "SPACE = drop   R = reset   ESC = quit", (72, 74), MUTED, small_font)
    if ball.waiting:
        draw_text(screen, "Ball is moving randomly above the board... press SPACE whenever", (420, 74), BLUE, small_font)

    board_rect = pygame.Rect(BOARD_LEFT, BOARD_TOP, BOARD_RIGHT - BOARD_LEFT, BOARD_BOTTOM - BOARD_TOP)

    launcher_left = BOARD_LEFT + 40
    launcher_right = BOARD_RIGHT - 40
    pygame.draw.line(screen, BLUE, (launcher_left, BOARD_TOP + 35), (launcher_right, BOARD_TOP + 35), 4)

    for peg_x, peg_y, peg_sound in pegs:
        pygame.draw.circle(screen, PEG, (int(peg_x), int(peg_y)), PEG_RADIUS)
        pygame.draw.circle(screen, (255, 255, 255), (int(peg_x - 2), int(peg_y - 2)), 2)

    for bucket in buckets:
        rect = pygame.Rect(bucket["left"], BUCKET_TOP, bucket["right"] - bucket["left"], BOARD_BOTTOM - BUCKET_TOP)
        pygame.draw.rect(screen, bucket["color"], rect)
        pygame.draw.rect(screen, BG, rect, width=2)

        label_rect = pygame.Rect(rect.left + 3, rect.top + 8, rect.width - 6, rect.height - 16)
        draw_wrapped_center(screen, bucket["title"], label_rect, BG, bucket_font)

        true_odds = bucket["chance"]
        physical_odds = bucket["visual_chance"]
        # Bottom bucket label shows physical Plinko odds, since that is what the ball actually experiences.
        # Use one decimal so tiny rounded-up buckets do not misleadingly jump from ~1.6% to 2%.
        draw_text(screen, f"{physical_odds:.1f}%", (rect.centerx, rect.bottom - 24), BG, bucket_font, center=True)

    for bucket in buckets[:-1]:
        x = int(bucket["right"])
        barrier_rect = pygame.Rect(x - 5, BUCKET_TOP, 10, BOARD_BOTTOM - BUCKET_TOP)
        pygame.draw.rect(screen, BG, barrier_rect)

    color = GREEN if ball.settled else YELLOW
    pygame.draw.circle(screen, color, (int(ball.x), int(ball.y)), BALL_RADIUS)
    pygame.draw.circle(screen, WHITE, (int(ball.x - 4), int(ball.y - 4)), 3)

    # Readable movie list / winner panel
    list_panel = pygame.Rect(BOARD_RIGHT + 25, BOARD_TOP, WIDTH - BOARD_RIGHT - 50, BOARD_BOTTOM - BOARD_TOP)
    pygame.draw.rect(screen, (17, 24, 39), list_panel, border_radius=18)
    pygame.draw.rect(screen, (48, 63, 91), list_panel, width=2, border_radius=18)
    draw_text(screen, "Movie List", (list_panel.left + 18, list_panel.top + 18), WHITE, font)
    draw_text(screen, "Buckets are randomized", (list_panel.left + 18, list_panel.top + 43), MUTED, small_font)

    # Winner display stays visible here instead of being hidden at the bottom
    winner_box = pygame.Rect(list_panel.left + 14, list_panel.bottom - 125, list_panel.width - 28, 105)
    pygame.draw.rect(screen, (12, 18, 32), winner_box, border_radius=14)
    pygame.draw.rect(screen, (48, 63, 91), winner_box, width=2, border_radius=14)

    if ball.winner:
        draw_text(screen, "Tonight's movie:", (winner_box.left + 14, winner_box.top + 14), MUTED, small_font)
        draw_wrapped_center(screen, ball.winner["title"], pygame.Rect(winner_box.left + 12, winner_box.top + 38, winner_box.width - 24, 52), GREEN, winner_font)
    else:
        draw_text(screen, "Press SPACE", (winner_box.centerx, winner_box.top + 28), MUTED, font, center=True)
        draw_text(screen, "to drop the ball", (winner_box.centerx, winner_box.top + 58), MUTED, small_font, center=True)

    y = list_panel.top + 78
    for i, bucket in enumerate(buckets, start=1):
        # Stop the list before it overlaps the winner box
        if y > winner_box.top - 58:
            draw_text(screen, "...", (list_panel.left + 18, y), MUTED, movie_list_font)
            break

        true_odds = bucket["chance"]
        line = f"{i}. {bucket['title']}"
        draw_text(screen, line, (list_panel.left + 18, y), bucket["color"], movie_list_font)
        rounded_note = "  •  rounded up" if bucket.get("was_rounded_up") else ""
        draw_text(screen, f"{true_odds:.2f}% true{rounded_note}", (list_panel.left + 18, y + 30), MUTED, small_font)
        y += 50

    # Small footer panel for recent picks
    panel = pygame.Rect(60, HEIGHT - 70, BOARD_RIGHT - BOARD_LEFT, 46)
    pygame.draw.rect(screen, (17, 24, 39), panel, border_radius=14)
    pygame.draw.rect(screen, (48, 63, 91), panel, width=2, border_radius=14)

    if history:
        draw_text(screen, "Recent picks: " + "  •  ".join(history[:3]), (panel.left + 18, panel.top + 14), MUTED, small_font)
    else:
        draw_text(screen, "Recent picks will show here", (panel.left + 18, panel.top + 14), MUTED, small_font)

    draw_winner_popup(ball)

    pygame.display.flip()


def main():
    buckets = make_buckets(MOVIES)
    pegs = make_pegs()
    ball = Ball()
    history = []

    while True:
        clock.tick(FPS)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    pygame.quit()
                    sys.exit()

                if event.key == pygame.K_SPACE:
                    if ball.waiting:
                        ball.drop()
                    elif not ball.active:
                        if ball.winner:
                            history.insert(0, ball.winner["title"])
                            history = history[:8]
                        ball.reset(waiting=True)

                if event.key == pygame.K_r:
                    ball = Ball()
                    history = []

        ball.update(pegs, buckets)
        draw_board(pegs, buckets, ball, history)


if __name__ == "__main__":
    main()
