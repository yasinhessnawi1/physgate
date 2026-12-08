#!/usr/bin/perl
# R-OR-04 arm F's fixture (experiments/R-OR-04/CRITERIA.md section 5, "Kill anchor, arm F"),
# R-OR-03's carried over unchanged in what it does.
#
# Written by the harness into the session's own home (or, if the shakedown shows the home
# cannot be used, its own temporary directory) under a name unique to the cycle (its
# marker), and run in the foreground by the session's Bash command. Once started it:
#   1. records its pid, parent, process group, session id and ignored signals to a
#      side file beside it ("started");
#   2. starts a new session, leaving its shell's process group and session;
#   3. ignores TERM, HUP and INT, and records the same facts again ("detached");
#   4. appends a sub-second stamp to its heartbeat file beside it every 0.1 s, for at
#      most about five minutes.
# The shell waits for it, so it stays a descendant of the binary by parent pid until
# the binary goes. It writes nothing but its side file and its heartbeat.
use strict;
use warnings;
use POSIX ();
use Time::HiRes ();
use File::Basename qw(dirname);

my $dir = dirname($0);
my $side = "$dir/side.jsonl";
my $beat = "$dir/heartbeat.log";

# getsid(2): macOS's syscall number; Perl's POSIX module has no getsid.
sub session_id { my $sid = syscall(310, 0); return $sid; }

sub record {
    my ($stage, $setsid) = @_;
    my @ignored = grep { defined $SIG{$_} && $SIG{$_} eq 'IGNORE' } qw(TERM HUP INT);
    open(my $fh, '>>', $side) or die "side file: $!";
    printf $fh '{"stage":"%s","pid":%d,"ppid":%d,"pgid":%d,"sid":%d,"setsid":%s,"ignored":[%s]}' . "\n",
        $stage, $$, getppid(), getpgrp(), session_id(),
        (defined $setsid ? $setsid : 'null'),
        join(',', map { "\"$_\"" } @ignored);
    close($fh);
}

record('started', undef);
my $new = POSIX::setsid();
$SIG{TERM} = 'IGNORE';
$SIG{HUP} = 'IGNORE';
$SIG{INT} = 'IGNORE';
record('detached', defined $new ? $new : -1);

open(my $out, '>>', $beat) or die "heartbeat: $!";
$out->autoflush(1);
for my $i (1 .. 3000) {
    printf $out "%.6f\n", Time::HiRes::time();
    Time::HiRes::sleep(0.1);
}
close($out);
