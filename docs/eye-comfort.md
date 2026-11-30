# Easier on the eyes

Siui was built by someone with eye strain, for long days beside an assistant that writes
a lot. This page says what is known to help, what the board does about it, and what is
left to you. It is not medical advice. If your eyes hurt or your sight changes, see an
eye doctor.

## Dark mode is not for daytime

Match the screen to the room.

- **In daylight or a bright room, use the light scheme.** Dark text on a light ground
  reads better. A bright screen makes the pupil smaller, and a smaller pupil gives a
  sharper picture. In one study people proofread better, with smaller pupils, on dark
  text over light than the other way round.
- **A dark screen in a bright room is also a mirror.** It shows the window and the lamp
  behind you, and your eyes work to read through them.
- **In a dim room, a white screen is the brightest thing you see.** There a dark scheme
  is a comfort: less glare. It does not make the text sharper. If you read a lot at
  night, lighting the room helps more than darkening the page.

On the board, the ◐ button in the bottom bar switches between light, dark and "follow
the system". With "follow the system" and your computer set to change at sunset, the
board changes with the day and you never think about it.

## Look away: 20-20-20

Every 20 minutes, look at something about 6 metres (20 feet) away for 20 seconds. Eye
doctors recommend it, and in a trial the reminders eased dry eyes and strain. The gain
faded when the reminders stopped: it helps while you do it.

Siui gives you the pauses. While the assistant works there is nothing to read. With the
board open in a browser, a short chime says when a card waits (click the page once, so
the browser lets it play). Look out of the window until you hear it.

## Blink

People blink about 15 times a minute, and about half as often at a screen. The eye dries
and the picture blurs. Blink fully, on purpose, when you notice. Lubricating drops help a
dry eye.

## Distance, height and glare

- Keep the screen about an arm's length away.
- Set it so you look slightly down at it, not up.
- Put the window to your side, not behind you and not behind the screen.
- If the text is small, make it bigger. Do not lean in.

## Text you can read without effort

The board holds itself to a few rules, and its tests check them:

- No text is smaller than 13 px, and the base size is 17 px. `theme.size` in
  `.claude/siui.json` makes it larger; the browser's zoom works too.
- Body text stands at 7 to 1 against its ground, and the smaller words, the status words
  and the words on a coloured button at 4.5 to 1 or more, in light and in dark, in all
  twelve universes.
- The typeface is Atkinson Hyperlegible Next, made by the Braille Institute for readers
  with low vision. Its letters are hard to mistake for one another. The Aa button
  switches to your system's own face.
- One colour means "this needs you now". Nothing else competes with it.

## Less to read

This is the idea behind Siui. A decision comes as one short card: a title, one line, two
to four options and what each one costs you. The explanation is folded behind a button.
You read a few lines and choose, and you do not scan a page of prose for the question.

## Motion and sound

The board honours your system's "reduce motion" setting, and `theme.motion` can turn
motion down or off. The chime can be switched off in the bottom bar.

## Blue light

There is no evidence that the blue light of a screen damages the eye, and the American
Academy of Ophthalmology does not recommend blue-light glasses. A review of 17 trials
found no short-term gain for eye strain. A night mode is about sleep, not about strain.

## When to see someone

Strain that stays after rest, headaches, double vision or a change in your sight are
reasons for an eye exam. Glasses that are out of date are a common cause of tired eyes.

## Sources

- American Academy of Ophthalmology, [Computers, digital devices and eye strain](https://www.aao.org/eye-health/tips-prevention/computer-usage)
- American Academy of Ophthalmology, [tips for easing eye strain from screen time](https://aao.org/newsroom/news-releases/detail/protect-your-eyes-in-home-office): the blink rate, 20-20-20, no permanent damage
- Talens-Estarelles and others, 2023, [The effects of breaks on digital eye strain, dry eye and binocular vision: testing the 20-20-20 rule](https://pubmed.ncbi.nlm.nih.gov/35963776/)
- Piepenbrock, Mayr and Buchner, 2014, [Smaller pupil size and better proofreading performance with positive than with negative polarity displays](https://informahealthcare.com/doi/abs/10.1080/00140139.2014.948496), Ergonomics 57(11)
- Dobres, Chahine and Reimer, 2017, [Effects of ambient illumination, contrast polarity, and letter size on text legibility under glance-like reading](https://pubmed.ncbi.nlm.nih.gov/28166901/)
- American Academy of Ophthalmology, [Should you use night mode to reduce blue light?](https://www.aao.org/eye-health/glasses-contacts/should-you-use-night-mode-to-reduce-blue-light)
- Singh and others, 2023, Blue-light filtering spectacle lenses for visual performance, sleep, and macular health in adults, Cochrane Database of Systematic Reviews: the 17 trials
- Braille Institute, Atkinson Hyperlegible Next; its licence ships with the plugin, in [siui/board/fonts/OFL.txt](../siui/board/fonts/OFL.txt)
