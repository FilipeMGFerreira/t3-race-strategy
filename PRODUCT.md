# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Each account has one or more roles, for example driver, engineer and admin together. On each car, a person has one or more of those roles as their tasks there. An admin runs the app and its accounts. An engineer creates workspaces, invites people, and edits a car's strategy. A driver is associated with one car's strategy (roster name plus a read-only driver area). A guest is a viewer only: they can open workspaces they belong to, but cannot edit strategy or settings. An engineer attaches a driver to one car; a person drives in only one workspace, and may have other roles in others.

## Product Purpose

T3 Racing is the pit-wall tool for one car's strategy, live timing, and the driver's own stint plan. Success is that each person opens the place their role allows without hunting through a stack of per-car links.

## Positioning

The same workspace feeds the engineer desk, Pit TV, and a driver's read-only stint page. The driver page follows that car's saved plan and live timing, including a countdown to the next stint and a three-car window of the race standings.

## Operating Context

Used during a race or a practice replay. Workspaces is the home list. Each workspace has an engineer desk, Pit TV, invites, and a drivers page. The same app header appears on the list, desk, Pit TV, driver area, and account pages. The driver page lists the driver's own stints, or the whole team's, with the expected time of day that follows live timing, the race-elapsed time, and how far each stint is from the saved plan. It also ranks the team's drivers by best lap, with the gap to the fastest, the stint it was set in and the laps each has completed. A practice replay can run faster than wall clock.

## Capabilities and Constraints

- Roles are admin, engineer, driver, and guest, and an account can have several. There is no public signup. An admin creates accounts, or an engineer sends a single-use invite. On a workspace People page, people are grouped by role, and someone with several roles on that car is listed in each group. Removing a person from one group keeps their other roles there. An engineer or admin adds an existing engineer, driver, or guest through separate Add engineer, Add driver, and Add guest forms, and can remove them. Invite stays a separate control for new accounts. An account can only be added in a role it already has, and only an admin gives roles. An invite can carry several roles for a new account, and never adds one to an existing account. A person still drives in only one workspace and needs a roster name. When existing accounts migrate from the old membership roles, former owners and editors become admins; former viewers become guests.
- Permissions belong to roles, not to individual accounts. An account may do everything any of its roles allows. On a car, only the roles the person has there count, except Admin, which covers every car. Someone who only drives starts in the driver area; someone who also edits or administers starts at Workspaces. The usual mix: drivers home to the driver area and may view the desk read-only; guests view desk and Pit TV; engineers and admins edit the desk and manage cars; Admin opens the admin panel. An admin edits those flags per role under Access.
- One shared app header holds the main menu on every page: Admin, Workspaces, Driver area, and Sign out. Admin appears for an admin. Driver area appears only for a driver. Workspaces is the list of cars, each with the photos and names of its drivers. An engineer or an admin adds a workspace from that list, edits its name, timing source, car number, and theme color, and deletes one after a confirmation. The theme is blue, red, green, or yellow, and it colors that workspace's desk, Pit TV, driver area, and related pages.
- The admin page lists every account. Its sub-menus are Users, Access, Passwords, Memberships, and Telegram. The Users list opens an account’s details and has an Add new user button. Details holds the account name, roles, email, and avatar, and can delete that account after a confirmation. An account's roles are chosen in its details, one or more. Taking a role away ends it on every car. Telegram holds the bot token, stored encrypted and never shown. Access edits permissions for each role: edit strategy, manage car, create workspace, view desk, Pit TV, driver area, and Admin.
- An engineer or an admin can connect a workspace to one Telegram channel. A bot publishes Race Control messages there, for the workspace's car and general messages or for all cars. Everyone in the workspace gets a button on the workspace list that opens the channel to subscribe. Someone who can manage the car, normally an engineer or an admin, can also send a team message to the channel from the desk. It carries their name and is marked apart from Race Control. The sender can ask all the car's drivers, or just one, to acknowledge it. Each driver asked confirms in the driver area, and the sender sees who has and who has not, and can send a reminder that names the drivers still missing.
- A driver with no car yet still sees Driver area, without a destination, until an engineer attaches them.

## Evidence on Hand

The running app is the evidence: the workspace list, the engineer desk, Pit TV, the driver page, invites, and the admin account panel. No marketing claims, testimonials, or launch assets are on file. Do not invent them.

## Product Principles

- An account can have several roles, chosen again on each car. Permissions are configured on the role and shared by every account with that role.
- A person drives one car. Engineers and guests may belong to many.
- The shared header menu is Admin, Workspaces, Driver area, and Sign out, and each item appears only when that person can use it.
- Shared strategy stays with the engineers. Guests watch the desk. Drivers have their own driver-area interface and may also view the desk read-only.
