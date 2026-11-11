# TimeWise

A desktop app for managing your own time: fixed events, flexible tasks booked into free time, habits, and letting someone you trust help manage your calendar.

## People and roles

**General User**:
Anyone who registered and verified their email. They manage their own events, tasks and habits.
_Avoid_: Customer, member, normal user

**Power User**:
A General User who has at least one approved Delegation. Nothing on the account says so; it follows from their Delegations.
_Avoid_: Assistant, manager, super user

**Admin**:
A user who manages accounts and sets the system defaults. Only another Admin can create one.
_Avoid_: Administrator, superuser, staff

**Owner**:
The user whose calendar a Delegation gives access to.

**Delegate**:
The user a Delegation gives access to someone else's calendar.
_Avoid_: Helper, assistant

**Delegation**:
One request for, and grant of, access from a Delegate to an Owner's calendar, at a Permission level.
_Avoid_: Share, access grant

**Permission**:
The level of a Delegation: View Only or Edit.

## Calendar

**Calendar item**:
Anything booked on a calendar. Every calendar item is either an Event or a Task.
_Avoid_: Entry, appointment

**Event**:
A calendar item at a fixed time, which can repeat.
_Avoid_: Meeting, appointment

**Task**:
A calendar item with a deadline and a duration but no fixed time. TimeWise books it into free time.
_Avoid_: To-do, job

**Time block**:
One booked piece of a Task. A Task that doesn't fit in one gap is split into several.
_Avoid_: Slot, chunk

**Task status**:
Where a Task stands, which follows from its Time blocks and deadline: Unscheduled (no Time blocks), Scheduled (some), Completed (every Time block done) or Missed (the deadline passed first).

**Unscheduled**:
A Task with no Time blocks booked yet, including one that didn't fit before its deadline.

**Auto-schedule**:
Booking a Task into the earliest free gap before its deadline, inside working hours.

**Clash**:
Two calendar items that overlap in time.
_Avoid_: Conflict, collision

**Overloaded**:
A day whose booked time is more than its working time.

**Working hours**:
The hours of a working day TimeWise may book Tasks into. The Admin sets the default and a user can set their own.

**Buffer**:
Free minutes TimeWise keeps around other calendar items when booking a Task.

**Day off**:
A day with no working hours, set by the Admin for everyone or by a user for themselves.

**Category**:
A colored label on a calendar item, managed by the Admin. Hidden, never deleted.

## Habits

**Habit**:
Something a user wants to do on chosen weekdays (all seven for a daily one), optionally at a set time.

**Habit log**:
The record that a Habit was done on one day. At most one per Habit per day.

**Streak**:
The number of scheduled days in a row a Habit was logged.

## Other

**Notification**:
A message telling a user about a request, an approval, or a change a Delegate made.
