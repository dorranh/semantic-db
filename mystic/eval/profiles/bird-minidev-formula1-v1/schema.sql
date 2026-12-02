CREATE TABLE "circuits" (
  "circuitid" BIGINT NOT NULL,
  "circuitref" VARCHAR NOT NULL,
  "name" VARCHAR NOT NULL,
  "location" VARCHAR,
  "country" VARCHAR,
  "lat" DOUBLE PRECISION,
  "lng" DOUBLE PRECISION,
  "alt" BIGINT,
  "url" VARCHAR NOT NULL,
  PRIMARY KEY ("circuitid")
);

CREATE TABLE "constructorresults" (
  "constructorresultsid" BIGINT NOT NULL,
  "raceid" BIGINT NOT NULL,
  "constructorid" BIGINT NOT NULL,
  "points" DOUBLE PRECISION,
  "status" VARCHAR,
  PRIMARY KEY ("constructorresultsid"),
  CONSTRAINT "constructorresults_constructorid_constructors" FOREIGN KEY ("constructorid") REFERENCES "constructors" ("constructorid"),
  CONSTRAINT "constructorresults_raceid_races" FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "constructorstandings" (
  "constructorstandingsid" BIGINT NOT NULL,
  "raceid" BIGINT NOT NULL,
  "constructorid" BIGINT NOT NULL,
  "points" DOUBLE PRECISION NOT NULL,
  "position" BIGINT,
  "positiontext" VARCHAR,
  "wins" BIGINT NOT NULL,
  PRIMARY KEY ("constructorstandingsid"),
  CONSTRAINT "constructorstandings_constructorid_constructors" FOREIGN KEY ("constructorid") REFERENCES "constructors" ("constructorid"),
  CONSTRAINT "constructorstandings_raceid_races" FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "constructors" (
  "constructorid" BIGINT NOT NULL,
  "constructorref" VARCHAR NOT NULL,
  "name" VARCHAR NOT NULL,
  "nationality" VARCHAR,
  "url" VARCHAR NOT NULL,
  PRIMARY KEY ("constructorid")
);

CREATE TABLE "driverstandings" (
  "driverstandingsid" BIGINT NOT NULL,
  "raceid" BIGINT NOT NULL,
  "driverid" BIGINT NOT NULL,
  "points" DOUBLE PRECISION NOT NULL,
  "position" BIGINT,
  "positiontext" VARCHAR,
  "wins" BIGINT NOT NULL,
  PRIMARY KEY ("driverstandingsid"),
  CONSTRAINT "driverstandings_driverid_drivers" FOREIGN KEY ("driverid") REFERENCES "drivers" ("driverid"),
  CONSTRAINT "driverstandings_raceid_races" FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "drivers" (
  "driverid" BIGINT NOT NULL,
  "driverref" VARCHAR NOT NULL,
  "number" BIGINT,
  "code" VARCHAR,
  "forename" VARCHAR NOT NULL,
  "surname" VARCHAR NOT NULL,
  "dob" DATE,
  "nationality" VARCHAR,
  "url" VARCHAR NOT NULL,
  PRIMARY KEY ("driverid")
);

CREATE TABLE "laptimes" (
  "raceid" BIGINT NOT NULL,
  "driverid" BIGINT NOT NULL,
  "lap" BIGINT NOT NULL,
  "position" BIGINT,
  "time" VARCHAR,
  "milliseconds" BIGINT,
  PRIMARY KEY ("raceid", "driverid", "lap"),
  CONSTRAINT "laptimes_driverid_drivers" FOREIGN KEY ("driverid") REFERENCES "drivers" ("driverid"),
  CONSTRAINT "laptimes_raceid_races" FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "pitstops" (
  "raceid" BIGINT NOT NULL,
  "driverid" BIGINT NOT NULL,
  "stop" BIGINT NOT NULL,
  "lap" BIGINT NOT NULL,
  "time" VARCHAR NOT NULL,
  "duration" VARCHAR,
  "milliseconds" BIGINT,
  PRIMARY KEY ("raceid", "driverid", "stop"),
  CONSTRAINT "pitstops_driverid_drivers" FOREIGN KEY ("driverid") REFERENCES "drivers" ("driverid"),
  CONSTRAINT "pitstops_raceid_races" FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "qualifying" (
  "qualifyid" BIGINT NOT NULL,
  "raceid" BIGINT NOT NULL,
  "driverid" BIGINT NOT NULL,
  "constructorid" BIGINT NOT NULL,
  "number" BIGINT NOT NULL,
  "position" BIGINT,
  "q1" VARCHAR,
  "q2" VARCHAR,
  "q3" VARCHAR,
  PRIMARY KEY ("qualifyid"),
  CONSTRAINT "qualifying_constructorid_constructors" FOREIGN KEY ("constructorid") REFERENCES "constructors" ("constructorid"),
  CONSTRAINT "qualifying_driverid_drivers" FOREIGN KEY ("driverid") REFERENCES "drivers" ("driverid"),
  CONSTRAINT "qualifying_raceid_races" FOREIGN KEY ("raceid") REFERENCES "races" ("raceid")
);

CREATE TABLE "races" (
  "raceid" BIGINT NOT NULL,
  "year" BIGINT NOT NULL,
  "round" BIGINT NOT NULL,
  "circuitid" BIGINT NOT NULL,
  "name" VARCHAR NOT NULL,
  "date" DATE NOT NULL,
  "time" VARCHAR,
  "url" VARCHAR,
  PRIMARY KEY ("raceid"),
  CONSTRAINT "races_circuitid_circuits" FOREIGN KEY ("circuitid") REFERENCES "circuits" ("circuitid"),
  CONSTRAINT "races_year_seasons" FOREIGN KEY ("year") REFERENCES "seasons" ("year")
);

CREATE TABLE "results" (
  "resultid" BIGINT NOT NULL,
  "raceid" BIGINT NOT NULL,
  "driverid" BIGINT NOT NULL,
  "constructorid" BIGINT NOT NULL,
  "number" BIGINT,
  "grid" BIGINT NOT NULL,
  "position" BIGINT,
  "positiontext" VARCHAR NOT NULL,
  "positionorder" BIGINT NOT NULL,
  "points" DOUBLE PRECISION NOT NULL,
  "laps" BIGINT NOT NULL,
  "time" VARCHAR,
  "milliseconds" BIGINT,
  "fastestlap" BIGINT,
  "rank" BIGINT,
  "fastestlaptime" VARCHAR,
  "fastestlapspeed" VARCHAR,
  "statusid" BIGINT NOT NULL,
  PRIMARY KEY ("resultid"),
  CONSTRAINT "results_constructorid_constructors" FOREIGN KEY ("constructorid") REFERENCES "constructors" ("constructorid"),
  CONSTRAINT "results_driverid_drivers" FOREIGN KEY ("driverid") REFERENCES "drivers" ("driverid"),
  CONSTRAINT "results_raceid_races" FOREIGN KEY ("raceid") REFERENCES "races" ("raceid"),
  CONSTRAINT "results_statusid_status" FOREIGN KEY ("statusid") REFERENCES "status" ("statusid")
);

CREATE TABLE "seasons" (
  "year" BIGINT NOT NULL,
  "url" VARCHAR NOT NULL,
  PRIMARY KEY ("year")
);

CREATE TABLE "status" (
  "statusid" BIGINT NOT NULL,
  "status" VARCHAR NOT NULL,
  PRIMARY KEY ("statusid")
);
