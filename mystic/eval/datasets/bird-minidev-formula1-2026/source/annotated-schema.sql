CREATE TABLE "circuits" (
    "circuitid" bigint, -- unique identification number of the circuit; example: [2, 3]
    "circuitref" text, -- circuit reference name; example: ['sepang', 'bahrain']
    "name" text, -- full name of circuit; example: ['Sepang International Circuit', 'Bahrain International Circuit']
    "location" text, -- location of circuit; example: ['Kuala Lumpur', 'Sakhir']
    "country" text, -- country of circuit; example: ['Malaysia', 'Bahrain']
    "lat" real, -- latitude of location of circuit; example: [2.76083, 26.0325]
    "lng" real, -- longitude of location of circuit; example: [101.738, 50.5106]
    "alt" bigint, -- example: []
    "url" text, -- url; example: ['http://en.wikipedia.org/wiki/Sepang_International_Circuit', 'http://en.wikipedia.org/wiki/Bahrain_International_Circuit']
    PRIMARY KEY ("circuitid")
);

CREATE TABLE "constructors" (
    "constructorid" bigint, -- the unique identification number identifying constructors; example: [1, 2]
    "constructorref" text, -- Constructor Reference name; example: ['mclaren', 'bmw_sauber']
    "name" text, -- full name of the constructor; example: ['McLaren', 'BMW Sauber']
    "nationality" text, -- nationality of the constructor; example: ['British', 'German']
    "url" text, -- the introduction website of the constructor; example: ['http://en.wikipedia.org/wiki/McLaren', 'http://en.wikipedia.org/wiki/BMW_Sauber']
    PRIMARY KEY ("constructorid")
);

CREATE TABLE "drivers" (
    "driverid" bigint, -- the unique identification number identifying each driver; example: [1, 2]
    "driverref" text, -- driver reference name; example: ['hamilton', 'heidfeld']
    "number" bigint, -- number; example: [44, 6]
    "code" text, -- abbreviated code for drivers; example: ['HAM', 'HEI']
    "forename" text, -- forename; example: ['Lewis', 'Nick']
    "surname" text, -- surname; example: ['Hamilton', 'Heidfeld']
    "dob" date, -- date of birth; example: ['1985-01-07', '1977-05-10']
    "nationality" text, -- nationality of drivers; example: ['British', 'German']
    "url" text, -- the introduction website of the drivers; example: ['http://en.wikipedia.org/wiki/Lewis_Hamilton', 'http://en.wikipedia.org/wiki/Nick_Heidfeld']
    PRIMARY KEY ("driverid")
);

CREATE TABLE "seasons" (
    "year" bigint, -- the unique identification number identifying the race; example: [1950, 1951]
    "url" text, -- website link of season race introduction; example: ['http://en.wikipedia.org/wiki/1950_Formula_One_season', 'http://en.wikipedia.org/wiki/1951_Formula_One_season']
    PRIMARY KEY ("year")
);

CREATE TABLE "races" (
    "raceid" bigint, -- the unique identification number identifying the race; example: [2, 3]
    "year" bigint, -- year; example: [2009]
    "round" bigint, -- round; example: [2, 3]
    "circuitid" bigint, -- circuit Id; example: [2, 17]
    "name" text, -- name of the race; example: ['Malaysian Grand Prix', 'Chinese Grand Prix']
    "date" date, -- duration time; example: ['2009-04-05', '2009-04-19']
    "time" text, -- time of the location; example: ['09:00:00', '07:00:00']
    "url" text, -- introduction of races; example: ['http://en.wikipedia.org/wiki/2009_Malaysian_Grand_Prix', 'http://en.wikipedia.org/wiki/2009_Chinese_Grand_Prix']
    PRIMARY KEY ("raceid"),
    FOREIGN KEY ("circuitid") REFERENCES "circuits" ("circuitid"),
    FOREIGN KEY ("year") REFERENCES "seasons" ("year")
);

CREATE TABLE "constructorresults" (
    "constructorresultsid" bigint, -- constructor Results Id; example: [1, 2]
    "raceid" bigint, -- race id; example: [18]
    "constructorid" bigint, -- constructor id; example: [1, 2]
    "points" real, -- points; example: [14, 8]
    "status" text, -- status; example: []
    PRIMARY KEY ("constructorresultsid"),
    FOREIGN KEY ("constructorid") REFERENCES "constructors" ("constructorid"),
    FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "constructorstandings" (
    "constructorstandingsid" bigint, -- unique identification of the constructor standing records; example: [1, 2]
    "raceid" bigint, -- id number identifying which races; example: [18]
    "constructorid" bigint, -- id number identifying which id; example: [1, 2]
    "points" real, -- how many points acquired in each race; example: [14, 8]
    "position" bigint, -- position or track of circuits; example: [1, 3]
    "positiontext" text, -- position text; example: ['1', '3']
    "wins" bigint, -- wins; example: [1, 0]
    PRIMARY KEY ("constructorstandingsid"),
    FOREIGN KEY ("constructorid") REFERENCES "constructors" ("constructorid"),
    FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "driverstandings" (
    "driverstandingsid" bigint, -- the unique identification number identifying driver standing records; example: [1, 2]
    "raceid" bigint, -- id number identifying which races; example: [18]
    "driverid" bigint, -- id number identifying which drivers; example: [1, 2]
    "points" real, -- how many points acquired in each race; example: [10, 8]
    "position" bigint, -- position or track of circuits; example: [1, 2]
    "positiontext" text, -- position text; example: ['1', '2']
    "wins" bigint, -- wins; example: [1, 0]
    PRIMARY KEY ("driverstandingsid"),
    FOREIGN KEY ("driverid") REFERENCES "drivers" ("driverid"),
    FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "laptimes" (
    "raceid" bigint, -- the identification number identifying race; example: [2]
    "driverid" bigint, -- the identification number identifying each driver; example: [1]
    "lap" bigint, -- lap number; example: [1, 2]
    "position" bigint, -- position or track of circuits; example: [10, 11]
    "time" text, -- lap time; example: ['1:52.965', '1:41.865']
    "milliseconds" bigint, -- milliseconds; example: [112965, 101865]
    PRIMARY KEY ("raceid", "driverid", "lap"),
    FOREIGN KEY ("driverid") REFERENCES "drivers" ("driverid"),
    FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "pitstops" (
    "raceid" bigint, -- the identification number identifying race; example: [842]
    "driverid" bigint, -- the identification number identifying each driver; example: [1, 2]
    "stop" bigint, -- stop number; example: [1, 2]
    "lap" bigint, -- lap number; example: [12, 24]
    "time" text, -- time; example: ['16:24:40', '16:45:48']
    "duration" text, -- duration time; example: ['22.552', '22.611']
    "milliseconds" bigint, -- milliseconds; example: [22552, 22611]
    PRIMARY KEY ("raceid", "driverid", "stop"),
    FOREIGN KEY ("driverid") REFERENCES "drivers" ("driverid"),
    FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "qualifying" (
    "qualifyid" bigint, -- the unique identification number identifying qualifying; example: [23, 24]
    "raceid" bigint, -- the identification number identifying each race; example: [19]
    "driverid" bigint, -- the identification number identifying each driver; example: [13, 8]
    "constructorid" bigint, -- constructor Id; example: [6, 1]
    "number" bigint, -- number; example: [2, 1]
    "position" bigint, -- position or track of circuit; example: [1, 2]
    "q1" text, -- time in qualifying 1; example: ['1:35.347', '1:35.645']
    "q2" text, -- time in qualifying 2; example: ['1:34.412', '1:34.188']
    "q3" text, -- time in qualifying 3; example: ['1:35.748', '1:36.230']
    PRIMARY KEY ("qualifyid"),
    FOREIGN KEY ("constructorid") REFERENCES "constructors" ("constructorid"),
    FOREIGN KEY ("driverid") REFERENCES "drivers" ("driverid"),
    FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "status" (
    "statusid" bigint, -- the unique identification number identifying status; example: [1, 2]
    "status" text, -- full name of status; example: ['Finished', 'Disqualified']
    PRIMARY KEY ("statusid")
);

CREATE TABLE "results" (
    "resultid" bigint, -- the unique identification number identifying race result; example: [23, 24]
    "raceid" bigint, -- the identification number identifying the race; example: [19]
    "driverid" bigint, -- the identification number identifying the driver; example: [8, 9]
    "constructorid" bigint, -- the identification number identifying which constructors; example: [6, 2]
    "number" bigint, -- number; example: [1, 4]
    "grid" bigint, -- the number identifying the area where cars are set into a grid formation in order to start the race.; example: [2, 4]
    "position" bigint, -- The finishing position or track of circuits; example: [1, 2]
    "positiontext" text, -- position text; example: ['1', '2']
    "positionorder" bigint, -- the finishing order of positions; example: [1, 2]
    "points" real, -- points; example: [10, 8]
    "laps" bigint, -- lap number; example: [56]
    "time" text, -- finish time; example: ['1:31:18.555', '+19.570']
    "milliseconds" bigint, -- the actual finishing time of drivers in milliseconds; example: [5478555, 5498125]
    "fastestlap" bigint, -- fastest lap number; example: [37, 39]
    "rank" bigint, -- starting rank positioned by fastest lap speed; example: [2, 6]
    "fastestlaptime" text, -- fastest Lap Time; example: ['1:35.405', '1:35.921']
    "fastestlapspeed" text, -- fastest Lap Speed; example: ['209.158', '208.033']
    "statusid" bigint, -- status ID; example: [1]
    PRIMARY KEY ("resultid"),
    FOREIGN KEY ("statusid") REFERENCES "status" ("statusid"),
    FOREIGN KEY ("constructorid") REFERENCES "constructors" ("constructorid"),
    FOREIGN KEY ("driverid") REFERENCES "drivers" ("driverid"),
    FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);
