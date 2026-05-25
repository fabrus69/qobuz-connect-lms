package Plugins::QobuzConnect::Settings;

use strict;
use base qw(Slim::Web::Settings);

use Slim::Utils::Log;
use Slim::Utils::Prefs;

my $log   = logger('plugin.qobuzconnect');
my $prefs = preferences('plugin.qobuzconnect');

sub name {
	return Slim::Web::HTTP::CSRF->protectName('PLUGIN_QOBUZCONNECT');
}

sub page {
	return Slim::Web::HTTP::CSRF->protectURI('plugins/QobuzConnect/settings/basic.html');
}

sub prefs {
	return ($prefs, qw(
		device_name
		player_mac
		user_id
		auth_token
		max_quality
		http_port
		proxy_port
		log_level
	));
}

sub handler {
	my ($class, $client, $params, $callback, @args) = @_;

	if ($params->{saveSettings}) {
		Plugins::QobuzConnect::Plugin->restart_bridge();
	}

	my $status = Plugins::QobuzConnect::Plugin->bridge_status();
	$params->{bridge_running} = $status->{running} ? 1 : 0;
	$params->{bridge_pid}     = $status->{pid} || '';

	my @players;
	for my $c (Slim::Player::Client::clients()) {
		push @players, { mac => $c->id(), name => $c->name() };
	}
	$params->{lms_players} = \@players;

	return $class->SUPER::handler($client, $params, $callback, @args);
}

1;
