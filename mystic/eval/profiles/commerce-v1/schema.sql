CREATE TABLE "customers" (
  "customer_id" INTEGER NOT NULL,
  "name" VARCHAR NOT NULL,
  "region" VARCHAR NOT NULL,
  "vip" BOOLEAN NOT NULL,
  "note" VARCHAR,
  "tier" SMALLINT NOT NULL,
  PRIMARY KEY ("customer_id")
);

CREATE TABLE "products" (
  "product_id" INTEGER NOT NULL,
  "name" VARCHAR NOT NULL,
  "category" VARCHAR NOT NULL,
  "weight_kg" REAL NOT NULL,
  "rating" DOUBLE PRECISION NOT NULL,
  "list_price" DECIMAL(18,2) NOT NULL,
  PRIMARY KEY ("product_id")
);

CREATE TABLE "exchange_rates" (
  "currency" VARCHAR NOT NULL,
  "rate_date" DATE NOT NULL,
  "chf_per_unit" DECIMAL(18,6) NOT NULL,
  PRIMARY KEY ("currency", "rate_date")
);

CREATE TABLE "business_calendar" (
  "calendar_date" DATE NOT NULL,
  "month_key" VARCHAR NOT NULL,
  "fiscal_year" INTEGER NOT NULL,
  "fiscal_quarter" SMALLINT NOT NULL,
  "business_day" BOOLEAN NOT NULL,
  PRIMARY KEY ("calendar_date")
);

CREATE TABLE "orders" (
  "order_id" BIGINT NOT NULL,
  "billing_customer_id" INTEGER NOT NULL,
  "shipping_customer_id" INTEGER,
  "status" VARCHAR NOT NULL,
  "order_date" DATE NOT NULL,
  "placed_at" TIMESTAMP WITH TIME ZONE NOT NULL,
  "local_placed_at" TIMESTAMP NOT NULL,
  "pickup_time" TIME NOT NULL,
  "total_minor" BIGINT NOT NULL,
  "tax_amount" DECIMAL(18,2) NOT NULL,
  "currency" VARCHAR NOT NULL,
  PRIMARY KEY ("order_id")
);

CREATE TABLE "order_items" (
  "order_id" BIGINT NOT NULL,
  "line_no" SMALLINT NOT NULL,
  "product_id" INTEGER NOT NULL,
  "quantity" INTEGER NOT NULL,
  "line_minor" BIGINT NOT NULL,
  PRIMARY KEY ("order_id", "line_no")
);

CREATE TABLE "refunds" (
  "refund_id" BIGINT NOT NULL,
  "order_id" BIGINT NOT NULL,
  "line_no" SMALLINT NOT NULL,
  "refund_minor" BIGINT NOT NULL,
  "refund_date" DATE NOT NULL,
  PRIMARY KEY ("refund_id")
);

CREATE TABLE "subscriptions" (
  "subscription_id" BIGINT NOT NULL,
  "customer_id" INTEGER NOT NULL,
  "start_date" DATE NOT NULL,
  "end_date" DATE,
  "monthly_minor" BIGINT NOT NULL,
  "status" VARCHAR NOT NULL,
  PRIMARY KEY ("subscription_id")
);

CREATE TABLE "customer_region_history" (
  "customer_id" INTEGER NOT NULL,
  "valid_from" DATE NOT NULL,
  "valid_to" DATE,
  "region" VARCHAR NOT NULL,
  PRIMARY KEY ("customer_id", "valid_from")
);

CREATE TABLE "exchange_rates_duplicate" (
  "currency" VARCHAR NOT NULL,
  "rate_date" DATE NOT NULL,
  "chf_per_unit" DECIMAL(18,6) NOT NULL
);

CREATE TABLE "customer_region_history_overlap" (
  "customer_id" INTEGER NOT NULL,
  "valid_from" DATE NOT NULL,
  "valid_to" DATE,
  "region" VARCHAR NOT NULL
);

CREATE TABLE "buyers" (
  "buyer_id" INTEGER NOT NULL,
  "buyer_name" VARCHAR NOT NULL,
  "region" VARCHAR NOT NULL,
  PRIMARY KEY ("buyer_id")
);

CREATE TABLE "buyer_directory" (
  "id" INTEGER NOT NULL,
  "name" VARCHAR NOT NULL,
  PRIMARY KEY ("id")
);
