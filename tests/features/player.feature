Feature: Guild player queue and playback management

  Scenario: Enqueue a single track
    Given an empty player
    When I enqueue 1 track
    Then the queue has 1 item

  Scenario: Enqueue multiple tracks
    Given an empty player
    When I enqueue 5 tracks
    Then the queue has 5 items

  Scenario: Play next pops from queue and sets current
    Given a player with 3 queued tracks
    When play_next is called
    Then current track is the first queued track
    And the queue has 2 items

  Scenario: Play next on empty queue starts idle
    Given an empty player
    When play_next is called
    Then current track is None
    And idle timer is started

  Scenario: Skip returns current and triggers next
    Given a playing player with 2 queued tracks
    When skip is called
    Then the skipped track is returned
    And play_next is triggered

  Scenario: Stop clears queue and disconnects
    Given a playing player with 2 queued tracks
    When stop is called
    Then the queue is empty
    And current track is None
    And the voice client is disconnected

  Scenario: Pause when playing
    Given a playing player
    When pause is called
    Then pause returns true
    And the voice client is paused

  Scenario: Resume when paused
    Given a paused player
    When resume is called
    Then resume returns true
    And the voice client is resumed

  Scenario: Play next while disconnected keeps the queue
    Given a disconnected player with 2 queued tracks
    When play_next is called
    Then current track is None
    And the queue has 2 items
