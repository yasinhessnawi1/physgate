"""The words that a quote of a design may be made of, and no others.

A list of bad words is never whole: another language, a brand, a nickname or a link is not in it.
So this is the other way round. These are the plain words of someone who makes, fits and measures
parts at a bench, each written out in every form it may have. A word that is not here refuses the
quote, however harmless it is, and the reader is told where the design's own line stands.

What is left out on purpose: every word for giving power, heat, fire and chemicals; every word that
starts something, lets it run or tries it out, or that leaves a step out or goes past it, also where
it means no more than a nut that is run down; for computers,
messages and links; for hands, eyes and what protects them, but for "by hand"; for how the design
came to be; and for this guide's own steps, warnings and stops.
"""

from __future__ import annotations

#: The words a sentence is held together with.
_SMALL = """
a about above across after again against all along also among an and any anywhere apart are around
as aside at away back be because been before behind being below beneath beside between beyond both
but by can cannot do does doesn't don't down during each either else enough every everything
exactly few first five for four from fully further half has have having here how if in inside
instead into is isn't it its itself just last later least less long many may more most much must
neither never next no none nor not nothing now of off on once one only onto or other others
otherwise out outside over own per plus rather same second see several should six so some
still such than that the their them then there these they third this those three through throughout
to together too toward towards twice two under until unto up upon was well were what when where
whether which while whole whose why will with within without won't would wrong yet you
"""

#: What is done to a part.
_DOING = """
add added adds adjust adjusted align aligned alternate apart applied apply assemble assembled
assembling assembly attach attached bear bearing bears bend bends bent bevel bevelled blow bolt
bolted bond bonded bonds bore bored bound break breaks bring brings brush build built carries carry
centre centred chamfer chamfered change changes check checked choose clamp clamped clean cleaned
clear cleared clears clip clipped close closed come comes count counter-bore counterbore
counterbored counterbores countersink countersunk cover covered covers cut cuts cutting damage
damages deburr deburred do done draw drawn drill drilled drilling drills drop dropped drops dry
ease enlarge enter enters even fall falls fasten fastened fastening feel fill fills find fit fits
fitted fitting fix fixed fixing flex flip fold folded follow give given gives glue glued grip
grips guide hang hangs held hold holding holds insert inserted keep keeps kept laid lay lean leans
lie lies lift lifted line lined locate located lock locked locks loosen loosened lower
lowered lubricate lubricated made make makes mark marked match matches mate mated mates mating
measure measured meet meets mesh meshes meshing mill milled modelled mount mounted move moved moves
note open open-ended opened order pass passed passes patch patched place placed point points
position positioned press pressed presses prevent prevents print printed printing prints pull
pulled push pushed pushes put puts raise raises reach reached reaches ream reamed reaming
reassemble reassembled reassembly received remove removed repeat replace replaced replaces rest
resting rests reverse reversed rotate rotation round rounded rub sand sanded saw sawn screw
screwed screws seat seated seating seats seen separate set sets show shows sit sits sitting slide
slides sliding slip slips slot slotted smooth space spaced spread square squared squeeze stand
standing stands stay stays stick sticks stiffen store supplied support supported
supports swing take taken tap taper tapered tapers tapped thread threaded tighten
tightened tightening tilt tilted tip tipped tips torque torqued touch touches trim trimmed turn
turned turning turns twist use used uses wait widen wipe wrap
"""

#: What a part is, or is a piece of.
_THINGS = """
abs acrylic adhesive allen aluminium aluminum anchor angle angles apex approach arm arms axis axle
axles ball balls band bar bars base beam beams bearings bed bench bit bits block blocks bodies body
bolts bores boss bosses bottom bottoms box boxes brace braces bracing bracket brackets brass bridge
bridges bronze bumper bumpers burr burrs bush bushes bushing bushings cam camera cameras cams cap
caps carbon card case ceiling ceilings centres chassis chips circle circlip clamps clearance
clearances clips cloth clutch collar collars column cone copper cork corner corners counterbore
crack cracks crossing crosslinked cylinder deck decks depth diameter diameters dimension dimensions
disc discs distance distances dowel dowels driver drivers ear ears edge edges elastic encoder
encoders end ends epoxy eva face faces fastener fastener's fasteners feeler feet felt fiber fibre
fillet fillets fit flange flanges flat flats floor foam foot frame frames friction front gap gaps
gauge gauges gear gearbox gearboxes gearmotor gearmotors gears glass-filled grease groove grooves
grub guides half halves handle head heads heel height heights hex hexagon hinge hole holes home
hook hooks hoop horn housing housings hub hubs inch inlet interference item jaw jaws jig joint
joints key keys keyway kit knife layer layers leg legs length lengths lens level lid
limit lip lips list lock-nut locker locknut locknuts loop lubricant lug lugs machine mandrel margin
mass mat metal metals middle mm motor motors mounts nose notch notches number nut nuts nylon o oil
oring pad pads pair pairs panel panels paper part parts pattern peg pegs petg piece pieces pilot
pin-hole pinion pivot pla plan plane plastazote plastic plastics plate plates platform play plier
pliers plywood pocket pockets polycarbonate polyethylene polypropylene pom post posts preload
profile ptfe rack radius rail rails ramp resin rib ribs rim rims ring rings rivet robot rod rods
roller room root row rows rubber rule ruler scale screwdriver screwdrivers section sections shaft
shafts shank shape sheet shelf shell shells shim shims shoulder shoulders side sides silicone size
sizes sleeve sleeves slope sloped slopes slots socket-head spacer spacers spacing spanner spanners
spare spline spot spring springs stack stacks stainless standoff standoffs steel stock
straight strap straps stress stresses strip strips strut stud studs surface surfaces tab table
tables tabs tang tape teeth thickness thread's thread-lock threadlock threads tolerance tool tools
tooth top tops track travel tray trays tube tubes tyre tyres underside upright uprights value
values vee vice wall walls washer washers way ways web webs wedge weight wheel wheels width widths
window wood workpiece wrench wrenches
"""

#: How it is, and where.
_HOW = """
able accurate actual additional alike always angled anticlockwise approximately available axial
axially backward backwards bare best better big bigger blind bought careful carefully central
centred clockwise close-fitting coarse coaxial common complete concentric correct crosswise day
deep deeper diagonal diagonally different direct directly double double-sided due easily easy empty
equal equally extra far fine finger-tight finished firm firmly flush forward forwards free freely
full gentle gently high higher horizontal horizontally hour hours identical inboard inner innermost
inward inwards large larger largest lateral left lengthways light lightly like little longer
longest longitudinal loose loosely low lowest main maximum mean minimum minute minutes mirror
mirrored moderate moulded narrow near nearest nearly new nominal normal normally opposite optional
order outboard outer outermost outward outwards overall own pan parallel perpendicular pitch plain
positive prevailing proper properly proud radial rear rectangular remaining remnant required right
rigid roll rough roughly seconds service sharp sideways similar single slack slight
slightly slow slowly small smaller smallest snug snugly soft solid spare speed standard steady
sticky stiff sufficient suitable tall taller tallest thick thicker thin thinner threadless tight
tightly time times true undamaged undersized uniform unthreaded upper upward upwards usual usually
vertical vertically visible wanted week wide wider yaw
"""

#: The material names and grades a note gives beside a part, and the standards of its screws.
_GRADES = """
a2 a4 ansi approx dia din en id iso ld45 max min nom od phillips pozidriv torx
"""

#: The words that may stand in a quote.
WORKSHOP: frozenset[str] = frozenset(
    " ".join((_SMALL, _DOING, _THINGS, _HOW, _GRADES)).split()
)  # fmt: skip

#: The words that hold a sentence together. A name that has one of them says something.
SMALL_WORDS: frozenset[str] = frozenset(_SMALL.split())

_DOCUMENT = """
access and appendix assembly checklist design dfm document files in installation integration
introduction manufacture manufacturing mechanical module modules notes of order overview procedure
readme record scope sequence skill specification std summary the tool
"""

#: The words of a heading that says which part of a document this is, and nothing of the work. A
#: heading of these alone is left out of a quote: so no word is here that names a part, a
#: condition or a deed.
OF_A_DOCUMENT: frozenset[str] = frozenset(_DOCUMENT.split())
#: And those that the title of a record may have besides, with the names of the design's parts.
OF_A_TITLE: frozenset[str] = frozenset(
    {"head", "kit", "mass", "on", "parts", "printed", "properties", "robot"}
)
