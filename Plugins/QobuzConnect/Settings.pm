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
		max_quality
		http_port
		proxy_port
		log_level
	));
}

sub handler {
	my ($class, $client, $params, $callback, @args) = @_;

	if ($params->{saveSettings}) {
		if ($params->{oauth_state}) {
			Plugins::QobuzConnect::Plugin->start_oauth($params->{oauth_state}, $params->{oauth_code});
		} else {
			# Allow SUPER::handler to persist the player before restarting.
			Slim::Utils::Timers::setTimer('Plugins::QobuzConnect::Plugin',
				Time::HiRes::time() + 0.1, \&Plugins::QobuzConnect::Plugin::restart_bridge);
		}
	}

	$params->{oauth_state_new} = Plugins::QobuzConnect::Plugin::oauth_nonce();
	$params->{oauth_status} = Plugins::QobuzConnect::Plugin::oauth_status();
	my $status = Plugins::QobuzConnect::Plugin->bridge_status();
	$params->{bridge_running} = $status->{running} ? 1 : 0;
	$params->{bridge_pid}     = $status->{pid} || '';

	$params->{qobuz_logged_in}    = $prefs->get('user_id') ? 1 : 0;
	$params->{qobuz_display_name} = $prefs->get('display_name') // '';
	$params->{qobuz_user_id}      = $prefs->get('user_id') // '';

	my @players;
	for my $c (Slim::Player::Client::clients()) {
		push @players, { mac => $c->id(), name => $c->name() };
	}
	$params->{lms_players} = \@players;

	return $class->SUPER::handler($client, $params, $callback, @args);
}

1;
