CREATE TABLE pressure_rechecks (
    fitting text PRIMARY KEY REFERENCES seat_fittings(code),
    masked_point smallint NOT NULL CHECK(masked_point BETWEEN 0 AND 5),
    phase text NOT NULL DEFAULT 'collecting' CHECK(phase IN ('collecting','queued','assessed')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE pressure_remeasurements (
    fitting text NOT NULL REFERENCES pressure_rechecks(fitting),
    load_state text NOT NULL CHECK(load_state IN ('empty','loaded')),
    tray_ref text NOT NULL UNIQUE,
    meter_value double precision NOT NULL CHECK(meter_value>=0 AND meter_value<=1000),
    witnessed_by text NOT NULL REFERENCES users(username),
    PRIMARY KEY(fitting,load_state)
);
CREATE TABLE pressure_recheck_fits (
    fitting text NOT NULL, load_state text NOT NULL,
    corrected_points double precision[] NOT NULL CHECK(cardinality(corrected_points)=6),
    reconstructed double precision[] NOT NULL CHECK(cardinality(reconstructed)=6),
    kernel_axes double precision[] NOT NULL CHECK(cardinality(kernel_axes)=3),
    relative_residual double precision NOT NULL CHECK(relative_residual>=0),
    maximum_residual double precision NOT NULL CHECK(maximum_residual>0),
    training_digest text NOT NULL CHECK(length(training_digest)=64),
    PRIMARY KEY(fitting,load_state),
    FOREIGN KEY(fitting,load_state) REFERENCES pressure_remeasurements(fitting,load_state)
);
