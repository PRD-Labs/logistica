# Logistica Ultima: post finem

## The warlord's manual

## What you know

You have a town, a name, and what old people remember: three towns that lie
*somewhere west* or *somewhere north*. There is no map in the machine and there
never will be. Get graph paper. Put your seat in the middle.

One square is one **march**: a day's walk on open ground, about 30 km. Reports
give bearings in marches. Eight compass points, whole marches, honest men doing
their best, so expect to redraw things. It is the real Earth, a long time after.

## The rule

A person walks one march a day with two days' food on his back. That is what a march **is**.
So one man, provisioned like that, can go one day out and one day back.
Everything past that is logistics.

* You can give him more. A back bears up to 10 days' food, but every day's food
  past two takes a twentieth off his pace. He speeds up as he eats it.
  `TAKE 6 DAYS FOOD` loads that much on each of them.

* Out of food, he spends days foraging. Good farmland feeds him more often than
  not. Desert does not. Hungry men walk at half pace, and then they die.
* He refills at your towns and your depots. Strangers feed a lone traveller
  about three times in five.
* A dead messenger sends no report. If someone is overdue, that is all you know.

Forest, hills and marsh take half as long again or twice as long; mountains
two and a half times. A handcart holds 40 rations and slows the party to seven
tenths. There is never more than one cart to a person. Riders go at double the pace. Armies starve faster than they fight.

## Orders

Press `O`, then `N`, and write a slip, one step on each line:

    GO TO PRAGUE
    HEAD EAST
    6 DAYS
    RETURN
    DONE

| step | what they do |
|---|---|
| `GO TO` place | walk to anywhere you have heard of. If nobody has been there and it is more than 8 marches off, they will not know the way |
| `HEAD` direction, `n DAYS` | walk by the compass for that many **days**, hungry ones included. Water stops them |
| `WAIT n` | stay put, watch |
| `DROP n` | bury rations as a depot, or unload them at your own town. No number: everything they can spare |
| `TALK`, `GIVE n` | ask a free town to join you, with a gift or without. Hungry towns are cheaper |
| `STORM` | take the place. Win and they stay as its garrison |
| `RAID` | take what you can carry, and keep walking |
| `HOLD n` | hold the road against everyone. At your own town, join its guard for good |
| `DIG n` | search the glass for guns, rounds and metal. It kills people |
| `LEARN` subject | stay and be taught something. See *Know-how* |
| `TEACH` subject | the other way round |
| `CUT n` | cut wood, in a forest or beside one |
| `SETTLE` name | found a town. Needs 40 people and empty ground |
| `BOARD` | take over a ship lying where they stand |
| `ARM` | hand all their guns, rounds, wood and metal to a town of yours. On the glass: bury their rounds |
| `RETURN` | come home. They do this anyway at the end of a slip |

Who goes: `TAKE 20 MEN 10 SPEARS 5 CARTS 200 FOOD`, `TAKE HORSES`, `TAKE BOAT`,
`TAKE SHIP`, `TAKE 100 WOOD`, `TAKE 10 GUNS 500 ROUNDS`. With nothing said, it is one man on foot.

Other slips:

* `FROM BRNO` sends people from another town of yours.
* `WORK 5 1 1 1 1 1` sets a town's hands, in tenths, to fields, feed, wood, arms, walls, study.
* `BAND 12`, then steps, gives new orders to people already out.
* `LEAD`, on any slip from your seat, means you go with them.
* `TELL ALL` sends a man to every town and band to say where you are.
* `UNDO`, `CLEAR`, `NAMES` and `HELP` do what they say.

**Orders for your seat are obeyed the day the server reads them. Orders for
anywhere else have to be walked there**, by one man with two days' food, and
the answer walks back. `PACK 6` gives that man six days' food instead (nine at
most). `RIDER` puts him on a horse, if you have one.

One slip can lay a road:

    TAKE 20 MEN 10 CARTS 400 FOOD
    HEAD SOUTH 2 DAYS
    DROP 100
    HEAD SOUTH 2 DAYS
    DROP 100
    RETURN

When you are done, `S` seals the slips and writes them on your disk as `OUTBOX`.
Email the disk to the server, or just the file `OUTBOX`.

The numbers in this manual are the usual ones. Your umpire may have changed some for
your game; `HELP` shows what your own machine has been told.

## Letters

You can write to another warlord. Send someone to any town of his:

    WRITE TO BRNO
    SAY BROTHER, THE WINTER IS LONG.
    SAY SEND BREAD AND I WILL SEND IRON.

`WRITE TO` is short for going there, handing it over and coming home. Add `SAY`
lines until the paper is full, at 160 letters. Your man leaves it with the town,
and its steward sends it on to wherever he thinks his warlord is.

So a letter is two walks, and the answer is two more. Your man may never arrive,
or arrive and never get back to say so. Hostile bands read what they take. The
one mercy is that whoever gets your letter also learns the road it came by, and
can write back.

## Trade

Two warlords can strike a bargain, once or as a standing route:

    GO TO BRNO
    OFFER 500 EUROPEAN ROUNDS
    FOR 200 FOOD
    EVERY 30 DAYS
    RETURN

You can offer food, feed, horses, wood, metal, arms and armour, guns and rounds. Leave out `EVERY` to trade once.
Add `SAY` lines if you want to explain yourself. The offer is made from the town
the slip leaves from, and gets a number.

He agrees with `ACCEPT 3`. That is a letter too: nothing moves until it reaches
your town. Then your steward loads carts and sends them, on time, without being
told again. They hand over the goods, load what is owed and walk home.

* The caravans are yours: your people, your carts, your food on the road.
* A caravan is as easy to rob as anyone. You will know only that it did not come
  back. The steward sends another; after three lost in a row he stops.
* No steward trades away his last fifteen days of food. Then you get less.
* `END 3` stops it, from either side, once word gets to the right town.

## Wood and carts

Wood comes from forest and nowhere else. The forests have grown a good deal since the
end, but there are countries with none.

A town in a forest cuts two a day for every hand you set to it, and a town one march
from a forest cuts one. Anywhere else they cut nothing, and you must send woodcutters out or
trade. Reports say where the forest lies.

| | wood |
|---|---|
| a cart | 20 |
| a wagon | 60 |
| a raft, for each person on it | 5 |
| the next level of walls | 300, then 600, then 900.. |

`TAKE 5 CARTS` uses the carts you have and builds the rest. Carts that come home are kept.

Anything can go on a cart or a wagon, mixed as you like. A cart with nothing else on it is
filled by any one of these, and a wagon by six times as much:

| | |
|---|---|
| food, feed, wood, metal | 40 |
| spears, bows | 40 |
| shields | 20 |
| suits of medium armour | 8 |
| suits of heavy armour | 5 |
| guns | 10 |
| rounds | 2,000 |

So half a load of metal leaves room for half a load of wood.

## Farms

In a town of yours the hands you set to `FIELDS` grow rations and the hands you set to
`FEED` grow animal feed. They work on farms. One man alone on a farm gets little out of it;
each one more makes the rest more use, up to ten. Your steward fills one farm before he
opens the next. There are only so many farms round a town, depending on the land, and hands
beyond that stand idle. Free towns grow no feed.

## Horses

`TAKE HORSES` means nobody walks. Everyone who is not driving a wagon needs a horse. Nobody
rides and pushes a cart.

`TAKE 2 WAGONS` takes two horses for each. A wagon holds six times as much as a cart, and
needs somebody to drive it. If the wagons are not there
your steward builds them, 60 wood apiece, provided his town knows how.

| | pace |
|---|---|
| on foot | 10 |
| with any handcarts | 7 |
| wagons, and somebody on foot beside them | 10 |
| wagons, and everybody driving or riding | 15 |
| everybody riding, no wagons | 20 |

So `TAKE 4 MEN 1 WAGON HORSES` is a driver, his team and three riders, and does a march and a half a
day.

A horse eats five feed a day. On steppe and farmland it eats grass instead. In deep
winter the grass is half as good, and it needs half its feed as well; without it, it goes at half
pace but lives. In forest, hills or desert it eats what you brought: four days' feed is always
packed if you have it, and `TAKE 200 FEED` puts more on the wagons. With nothing to eat
at all horses slow to half pace, and after three days they start to die. Wagons without horses
are left by the road, with everything the others cannot carry.

Horses breed slowly in a town that feeds them. If you let the feed run out in winter
the herd shrinks, but a town with grass near it always keeps a few, usually four. Hungry
men eat horses.

## Know-how

Some things have been forgotten: **bows, wagons, better farming, horse breeding, medium
armour** and **heavy armour**. You can use what you find ready made, but a town can only make a
thing, or do it well, when its people know how.

Here and there a town remembers. Your people will say so: *They make good bows here.* Send some
to learn:

    TAKE 5 MEN 5 CARTS 200 FOOD
    GO TO BRNO
    LEARN BOWS
    RETURN

* They stay until they have it. The more of them, the sooner. Bows take five people twenty days;
  heavy armour takes ten of them a hundred.
* A free town wants food for its trouble, more for harder things. If you have raided it, it will
  teach you nothing.
* Another warlord's town teaches nobody without a bargain: `OFFER 300 FOOD FOR BOWS TEACHING`. He
  does not forget it by selling it.
* **What they learn is in their heads.** Your town knows it when they get home. If nobody gets
  home, nobody knows it.
* What one of your towns knows, the others do not. `TEACH BOWS`, in place of `LEARN`, sends
  people from a town that knows to one that does not.
* Take a town and you have what it knows.

`STUDY BOWS` is for when nobody will teach you. The town works it out with the hands you set to
study. It takes five times as long.

Nobody can follow heavy armour who does not know medium armour.

**Better farming has levels**, ten of them unless your umpire says otherwise. Each adds another tenth
to what your farms grow, so level 5 gives half as much again. They come one at a time, and
each takes longer than the last.

* `LEARN BETTER FARMING` teaches the next level, if the town is ahead of you. Write it twice to stay for two.
* Free towns differ: *They farm well (level 3) here.* The best teachers may live far away.
* `TEACH` and each bargain raise a town by one level, never past the teacher's own.
* `STUDY BETTER FARMING` goes on from one level to the next until you stop it.

## Arms and armour

`MAKE BOWS` tells a town what the hands set to `ARMS` should make. It goes on until you say
otherwise. A town starts on spears. It must know how to make bows and the heavier armour first.

| | takes | days of work | |
|---|---|---|---|
| `SPEARS` | 1 wood | 50 | better still against riders |
| `BOWS` | 2 wood | 80 | best of all behind walls |
| `SHIELDS` | 3 wood | 60 | light armour |
| `MEDIUM ARMOUR` | 10 metal | 200 | |
| `HEAVY ARMOUR` | 25 metal | 400 | |

Metal comes from the glass and from nowhere else. Send people to `DIG`, and carts to bring it
home. A party can `TAKE 100 METAL` to another town.

To arm another town, `TAKE` more than your people can wear, with wheels to put it on, and
`ARM` when they get there. They hand over all but what they are using.

A man carries one weapon and wears one kind of armour. Armour stops some of the blows: the
heavier, the more. It is little use against guns. Worn on the back it slows you like so
many days' food, two for a shield, five for medium and eight for heavy, unless there is room
for it on a cart or a wagon.

Riders fight better in the open. At a wall they are only men.

## Guns

Nobody can make a gun or a cartridge any more. Every town has a fifth of what its
people would own today, so America is flush and Japan has next to nothing. Digging
on glass finds more, wherever there used to be many.

Rounds are another matter. Some glassed cities have them and some have none, and it depends
on where in the world you dig. The more there are, the more your diggers find in a day. A day
without any may be bad luck, or the city may be empty: nobody can tell you which. **What has
been dug up is gone for good.** The only rounds that will ever turn up there again are those
somebody leaves: when a party dies on the glass, or cannot carry all it has, or is told to
`ARM` there, which buries its rounds for the next digger, whoever he is.

A gunman is worth nearly three men with spears, and every fight costs him 20
rounds. He carries 40. Beyond that a cart holds 2,000 rounds, or 10 spare guns,
or 40 rations, and you choose.

**Rounds fit only guns of their own make.** There are six: American, Latin,
European, African, Asian, Pacific. Say which if you have several:
`TAKE 10 AMERICAN GUNS 500 AMERICAN ROUNDS`. Say nothing and
the steward hands out whichever he has most use of.

## Ships

`TAKE BOAT` means a raft. Anybody with the wood can build one in three days. It keeps to the
shore and will cross a strait, never a sea.

There are 40 real ships in the world and there will never be more. If one lies in
your harbour, `TAKE SHIP`. She holds 150 people and 60 carts, and 60 days' food if
she sails from your own port. She stays where you land. Leave someone with her.

## Moving

Put `LEAD` on a slip and you go too. While you are on the road:

* You see what the band sees, the same day.
* `BAND 12`, with its own number, gives it new orders at once. Any other order
  needs a messenger, and he comes out of the men around you.
* If the band dies, so do you.

End the slip in a town of yours (`GO TO` it, and no `RETURN`), or `STORM` or
`SETTLE` one, and it is your seat. Your old steward knows where you said you were
going and sends messengers after you. **Nobody else knows you have moved.** They
go on writing to the old place until somebody tells them. `TELL ALL` does it.
If a messenger cannot find you, his satchel waits where he gave up.

## Reports

Your reports arrive on a disk of their own. Press `F`, put it in when you are
asked, then put your own disk back. Your campaign lives on your own disk.

On a real C64 your reports are plain files attached to the email, `INBOX` and sometimes
`UPDATE 1` and `UPDATE 2`. Save them under those names on any disk. If you save them on
your own, there is nothing to swap: press `F` and leave it in. The game deletes `INBOX`
once it has read it, to make room for the next.

Now and then the disk also has a newer game on it. Yours will say so and offer to
install it. Say `Y`. If the update is on another disk it asks you to change them,
twice each way. It takes several minutes on a real drive. The old game stays until the new one has been checked and
written, and your campaign is not touched. You can put it off: `U` on the main screen
does it later. Then load the game again. If the power fails at the very end and
`LOAD"*",8` no longer finds the game, `LOAD"NEW GAME",8` will.

The words you can use, and what there is to carry and trade, also come on the disk.
They can change during a war. `HELP` always shows the current ones.

Everything a party saw, leg by leg, arrives together when they get home. Big
parties spare a runner for news that will not wait. What you read is as old as
the walk back. The names list says when each thing was last *seen*, not what is
true.

## Keeping what you have

* Everyone eats a ration a day. Fields give several times more in summer than in
  winter, and south of the equator the year runs the other way.
* A town that hears nothing from you for 30 days starts to ask if you are dead.
  At 60 it stops being yours. Any messenger who calls resets the count.
* Raiders come for food. Walls and guards help.
* If your seat falls you run to your nearest town. If there is none, it is over,
  and you may `JOIN` again.

## Ambition

Press `A`. Declare one thing at a time:

* **Bread**: feed this many souls, with twenty days in store.
* **Crown**: hold this many places.
* **Road**: one man reaches a far city, by its old name, and comes home alive.
* **Throne**: rule a named city.

Renown is what it is all for, and distance is what earns it. Giving up an
ambition costs 20.
